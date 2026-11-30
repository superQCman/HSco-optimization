"""Capture genuine source RNG tensors, then independently run CPU replay without GPU."""
import argparse
from collections import Counter
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

import numpy as np
import torch

OPS = {"aten.randn.default", "aten.randn_like.default", "aten.exponential_.default", "aten.randperm.default"}
HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    with path.open('x') as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write('\n')


def geometry(t):
    return dict(shape=list(t.shape), stride=list(t.stride()), offset=t.storage_offset(), dtype=str(t.dtype).split('.')[-1])


def encode(value):
    if isinstance(value, torch.Tensor):
        return {'tensor': geometry(value)}
    if isinstance(value, (torch.device, torch.dtype, torch.memory_format, torch.layout)):
        return str(value)
    if value is None or isinstance(value, (int, float, bool, str)):
        return value
    if isinstance(value, (tuple, list)):
        return [encode(x) for x in value]
    raise TypeError(type(value))


def decode(value):
    if isinstance(value, dict):
        geom = value['tensor']
        shape, stride, offset = (geom[k] for k in ('shape', 'stride', 'offset'))
        n = offset + 1 + sum((s - 1) * d for s, d in zip(shape, stride)) if all(shape) else offset
        data = torch.empty(n, dtype=getattr(torch, geom['dtype']), device='cpu')
        return torch.as_strided(data, shape, stride, storage_offset=offset)
    if isinstance(value, list):
        return [decode(x) for x in value]
    if isinstance(value, str) and value.startswith('torch.'):
        return getattr(torch, value[6:])
    return value


def state_hex(state):
    return bytes(state.tolist()).hex()


def value_array(tensor):
    # Clone even CPU tensors: replay must retain individual in-place outputs.
    return tensor.detach().cpu().contiguous().numpy().copy()


def pair_key(i):
    return f'v{i:03d}'


def cuda_geometry():
    res = {'device': torch.cuda.get_device_name(0)}
    driver = C.CDLL('libcuda.so.1')
    for name, attr in [('multiprocessors', 16), ('threads_per_multiprocessor', 39)]:
        dest = C.c_int()
        assert driver.cuDeviceGetAttribute(C.byref(dest), attr, 0) == 0
        res[name] = dest.value
    return res


class CaseCapture:
    def __init__(self, label, seed, offset, output):
        self.label, self.seed, self.offset, self.output = label, seed, offset, output
        self.rows, self.arrays, self.steps = [], {}, []

    def observe_op(self, call, func, args, kwargs, step, event, stage):
        if str(func) not in OPS:
            return call(func, args, kwargs)
        before = state_hex(torch.cuda.get_rng_state())
        given = [encode(x) for x in args], {k: encode(v) for k, v in kwargs.items()}
        out = call(func, args, kwargs)
        after = state_hex(torch.cuda.get_rng_state())
        key = pair_key(len(self.rows))
        self.arrays[key] = value_array(out)
        self.rows.append(dict(key=key, step=step, event=event, stage=stage, op=str(func),
                              args=given[0], kwargs=given[1], before=before, after=after,
                              output=geometry(out), inplace=bool(args and out is args[0])))
        return out

    def finish(self, **metadata):
        np.savez_compressed(self.output / (self.label + '-cuda.npz'), **self.arrays)
        write(self.output / (self.label + '-cuda.json'),
              dict(label=self.label, seed=self.seed, offset=self.offset, steps=self.steps,
                   rows=self.rows, rng_end=state_hex(torch.cuda.get_rng_state()), **metadata))


def capture(output, lock):
    assert torch.cuda.device_count() == 1
    torch.cuda.init()
    gpu = cuda_geometry()
    assert gpu == lock['geometry'], gpu
    write(output / 'runtime-cuda.json', dict(torch=torch.__version__, cuda=torch.version.cuda, **gpu))
    sys.path.insert(0, '/reference/model_snapshot')
    from capture_td import TDMPC2, ROOT, load_cfg, make_env, run_prefix, set_seed, sha
    from capture_common_fp32 import CommonFP32Reference, PairedOperatorCapture, compare_passes

    spec = read(Path('/previous/configs/TD_SCENARIO.json'))
    quality = spec['quality']
    effective = read(Path('/previous/configs/effective_A.json'))['effective']
    spec['steps'] = lock['steps']
    checkpoint = ROOT / spec['checkpoint']
    assert sha(checkpoint) == spec['checkpoint_sha256']
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.use_deterministic_algorithms(True)
    set_seed(spec['seed'])
    cfg = load_cfg(spec['task'], checkpoint, False)
    cfg.seed = spec['seed']
    make_env(cfg)
    agent = TDMPC2(cfg)
    agent.load(torch.load(checkpoint, map_location='cpu', weights_only=True))

    class Capture(PairedOperatorCapture):
        def __init__(self, agent, reference, fixture):
            super().__init__(agent, reference)
            self.fixture = fixture

        def execute(self, func, args, kwargs):
            return self.fixture.observe_op(super().execute, func, args, kwargs, self.step,
                                           len(self.rows), self.stage)

        def observe_step(self, controller, env):
            self.fixture.steps.append(dict(step=self.step, rng=state_hex(torch.cuda.get_rng_state()),
                                           calls=len(self.fixture.rows)))
            return self.reference.observe(controller, env)

    for seed in lock['genuine_seeds']:
        spec.update(seed=seed, scene_id=f'walker-walk-{seed}')
        reference = CommonFP32Reference(effective, quality)
        fixture = CaseCapture(f'walker-{seed}', seed, 0, output)
        audit = Capture(agent, reference, fixture)
        result = run_prefix(agent, cfg, spec, capture=audit, step_observer=audit.observe_step)
        assert len(result['steps']) == lock['steps'] and len(fixture.steps) == lock['steps']
        source_parity = None
        if seed == 119:
            prior = read(Path('/previous/raw/P2/walker_119/trace.json'))
            prior['steps'] = prior['steps'][:lock['steps']]
            source_parity = compare_passes(prior, result, 0., 0.)
        fixture.finish(kind='genuine', source_parity=source_parity, source_trace=result,
                       event_count=len(audit.rows), gemm_reference=reference.counts())
        print(f'captured {fixture.label}: {len(fixture.rows)} RNG calls', flush=True)

    # Pin fixed offsets independent of the sampler, including a >32-bit offset,
    # a second grid-stride iteration, all four lanes, and equal radix keys.
    aten = torch.ops.aten
    mixed = lock['isolated_mixed']
    fixture = CaseCapture('isolated-mixed', mixed['seed'], mixed['offset'], output)
    reset_cuda_state(fixture.seed, fixture.offset)
    length = mixed['large_numel']
    dev = torch.device('cuda:0')
    tests = [
        (aten.randn.default, ([length],), {'device': dev, 'dtype': torch.float32}),
        (aten.randn_like.default, (torch.empty_strided((3, 4), (1, 3), device=dev),), {}),
        (aten.exponential_.default, (torch.empty((11, 7), device=dev)[1:10:2, 1:6:2],), {'lambd': 1.5}),
        (aten.randn.default, ([0, 2],), {'device': dev, 'dtype': torch.float32}),
        (aten.randperm.default, (5,), {'device': dev, 'dtype': torch.int64}),
    ]
    for i, (func, args, kwargs) in enumerate(tests):
        fixture.observe_op(lambda f, a, k: f(*a, **k), func, args, kwargs, 0, i, 'isolated')
    fixture.finish(kind='isolated')
    for seed in lock['isolated_tie_seeds']:
        fixture = CaseCapture(f'tie-{seed}', seed, 0, output)
        reset_cuda_state(seed, 0)
        fixture.observe_op(lambda f, a, k: f(*a, **k), aten.randperm.default, (5,),
                           {'device': dev, 'dtype': torch.int64}, 0, 0, 'isolated')
        fixture.finish(kind='tie')


def reset_cuda_state(seed, offset):
    torch.cuda.set_rng_state(torch.tensor(list(struct.pack('<QQ', seed, offset)), dtype=torch.uint8, device='cpu'))


def replay(output, lock):
    from walker_rng import Sampler
    assert not torch.cuda.is_available(), 'CPU replay must not see a GPU'
    labels = [f'walker-{s}' for s in lock['genuine_seeds']] + ['isolated-mixed'] + [f'tie-{s}' for s in lock['isolated_tie_seeds']]
    reports = []
    for label in labels:
        case = read(output / (label + '-cuda.json'))
        sampler = Sampler(case['seed'], case['offset'])
        step_states = [state_hex(sampler.get_state())]
        details, generated = [], {}
        with np.load(output / (label + '-cuda.npz'), allow_pickle=False) as raw:
            for row in case['rows']:
                key, name = row['key'], row['op']
                args = tuple(decode(x) for x in row['args'])
                kwargs = {k: decode(v) for k, v in row['kwargs'].items()}
                before = state_hex(sampler.get_state())
                cpu = sampler.apply(name, args, kwargs)
                after = state_hex(sampler.get_state())
                step_states.append(after)
                a, b = raw[key], value_array(cpu)
                generated[key] = b
                meta_ok = geometry(cpu) == row['output'] and row['inplace'] == bool(args and cpu is args[0])
                meta_ok &= a.shape == b.shape and a.dtype == b.dtype
                if meta_ok and a.dtype.kind == 'f':
                    good = np.isclose(b, a, rtol=lock['rtol'], atol=lock['atol'])
                    max_abs = float(np.max(np.abs(a.astype(np.float64) - b))) if a.size else 0.
                elif meta_ok:
                    good = a == b
                    max_abs = float(np.max(np.abs(a - b))) if a.size else 0.
                else:
                    good, max_abs = np.zeros_like(a, dtype=bool), None
                state_ok = before == row['before'] and after == row['after']
                details.append(dict(key=key, op=name, event=row['event'], step=row['step'],
                                    state_ok=state_ok, layout_and_alias_ok=meta_ok,
                                    values=a.size, values_outside=int(a.size - np.count_nonzero(good)),
                                    bitwise=a.tobytes() == b.tobytes(), max_abs=max_abs,
                                    sampler_before=before, sampler_after=after,
                                    tie_islands=sampler.last_tie_islands))
        np.savez_compressed(output / (label + '-cpu.npz'), **generated)
        steps_ok = all(step_states[x['calls']] == x['rng'] for x in case['steps'])
        end_ok = step_states[-1] == case['rng_end']
        source_ok = (not case.get('source_parity') or
                     case['source_parity']['pass'] and case['source_parity']['bitwise_rollout_match'])
        report = dict(label=label, kind=case['kind'], source_ok=source_ok, steps_ok=steps_ok, end_ok=end_ok,
                      final_offset=sampler.offset, counts=dict(Counter(d['op'] for d in details)),
                      by_step={str(x['step']): dict(Counter(d['op'] for d in details if d['step'] == x['step'])) for x in case['steps']},
                      state_failures=sum(not d['state_ok'] for d in details),
                      geometry_failures=sum(not d['layout_and_alias_ok'] for d in details),
                      values=sum(d['values'] for d in details),
                      values_outside=sum(d['values_outside'] for d in details),
                      calls=len(details), bitwise_calls=sum(d['bitwise'] for d in details),
                      max_abs=max((d['max_abs'] for d in details if d['max_abs'] is not None), default=None),
                      tie_islands=sum(d['tie_islands'] or 0 for d in details))
        report['pass'] = steps_ok and end_ok and source_ok and not any(report[k] for k in ('state_failures', 'geometry_failures', 'values_outside'))
        if label.startswith('walker-'):
            report['pass'] &= set(report['counts']) == OPS and all(set(step) == OPS for step in report['by_step'].values())
            report['pass'] &= not case['gemm_reference']['gemms_out_of_tolerance']
        write(output / (label + '-cpu.json'), dict(result=report, details=details))
        reports.append(report)
        print(label, 'pass' if report['pass'] else 'FAIL', report['calls'], report['values_outside'], report['max_abs'], flush=True)
    # Require an actual tie exercised in the isolated GPU comparison.
    tie_coverage = any(r['kind'] == 'tie' and r['tie_islands'] for r in reports)
    passed = tie_coverage and all(r['pass'] for r in reports)
    write(output / 'result.json', dict(pass_=passed, tie_coverage=tie_coverage, torch=torch.__version__,
                                      gpu_available=False, atol=lock['atol'], rtol=lock['rtol'], reports=reports))
    return 0 if passed else 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('capture', 'replay'))
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    lock = read(HERE / 'VALIDATION_LOCK.json')
    assert os.sched_getaffinity(0) == {lock['cpu']}
    assert torch.__version__ == lock['torch']
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    if args.mode == 'capture':
        capture(args.output, lock)
        return 0
    return replay(args.output, lock)


if __name__ == '__main__':
    sys.exit(main())
