"""Record unmodified pinned source topk operands/results and independent probes."""
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, '/admission')
from native_diff import (CommonFP32Reference, PairedOperatorCapture, ROOT, TDMPC2,
                         compare_passes, cpu_inputs, load_cfg, make_env, read,
                         record_outputs, run_prefix, save, set_seed, sha)

OUT = Path('/selection/raw')
SRC = Path('/previous')
OLD = Path('/admission')
OP = 'aten.topk.default'
OPERATOR = torch.ops.aten.topk.default


def digest(*arrays):
    result = hashlib.sha256()
    for array in arrays:
        result.update(array.tobytes())
    return result.hexdigest()


def as_array(t):
    return t.detach().cpu().contiguous().numpy().copy()


class Recorder:
    def __init__(self):
        self.bank = {}
        self.rows = []

    def add(self, key, cpu_args, kwargs, ref, native, **labels):
        x, *scalars = cpu_args
        score = as_array(x)
        source_v, source_i = map(as_array, ref)
        native_v, native_i = map(as_array, native)
        bits = score.view(np.uint32)
        counts = np.unique(bits, return_counts=True)[1]
        positions = np.flatnonzero(source_i != native_i).tolist()
        assert score.shape == (512,) and score.dtype == np.float32
        assert source_i.shape == (64,) and source_i.dtype == np.int64
        assert source_v.dtype == np.float32
        row = dict(key=key, args=scalars, kwargs=kwargs, **labels, shape=list(x.shape),
                   stride=list(x.stride()), storage_offset=x.storage_offset(),
                   source_sha=digest(source_v, source_i), native_sha=digest(native_v, native_i),
                   input_sha=digest(score), input_tie_groups=int((counts > 1).sum()),
                   mismatched_index_positions=positions,
                   mismatch_source_indices=source_i[positions].tolist(),
                   mismatch_native_indices=native_i[positions].tolist())
        self.rows.append(row)
        for name, array in zip(('scores', 'source_v', 'source_i', 'native_v', 'native_i'),
                               (score, source_v, source_i, native_v, native_i)):
            self.bank[f'{key}_{name}'] = array
        return row


class Capture(PairedOperatorCapture):
    def __init__(self, agent, mode, route, recorder, original):
        super().__init__(agent, mode)
        self.route, self.recorder, self.original = route, recorder, original

    def execute(self, func, args, kwargs):
        event = len(self.rows)
        name, step = str(func), self.step
        assert self.route[event] == (name, step), (event, name, step, self.route[event])
        if name != OP:
            return super().execute(func, args, kwargs)
        cpu_args, cpu_kwargs = cpu_inputs((args, kwargs))
        ref = super().execute(func, args, kwargs)
        native = func(*cpu_args, **cpu_kwargs)
        audit = record_outputs(ref, native, (args, kwargs), (cpu_args, cpu_kwargs), False)
        assert self.original[event] == dict(event=event, name=name, step=step, **audit), (event, audit)
        self.recorder.add(f'event_{event}', cpu_args, cpu_kwargs, ref, native,
                          kind='walker119', event=event, step=step, original_audit_exact=True)
        return ref


def probes(recorder):
    rng = np.random.default_rng(602719)
    # Input patterns deliberately independent of the Walker trajectory; scores are not fitted.
    cutoff = np.concatenate((np.arange(3, 32, dtype=np.float32), np.full(110, 2, np.float32),
                             np.arange(-373, 0, dtype=np.float32)))
    near = np.uint32(0x3f800000) + np.arange(512, dtype=np.uint32)
    signed_zero = rng.choice(np.array([0x80000000, 0x00000000, 0x00000001, 0x80000001,
                                       0x7f800000, 0xff800000], dtype=np.uint32), 512)
    specials = rng.choice(np.array([0x7fc00101, 0xffc00123, 0x7fc00000, 0xff800000,
                                    0x7f800000, 0x3f800000, 0xbf800000], dtype=np.uint32), 512)
    patterns = {
        'all_equal': np.ones(512, dtype=np.float32),
        'cutoff_tie': rng.permutation(cutoff),
        'internal_ties': rng.choice(np.arange(-24, 24, dtype=np.float32), 512),
        'one_ulp': rng.permutation(near).view(np.float32),
        'signed_zero_and_inf': signed_zero.view(np.float32),
        'nan_payload': specials.view(np.float32),
        'one_ulp_above_cutoff': rng.permutation(np.concatenate([near[-15:], np.full(497, near[11], dtype=np.uint32)])).view(np.float32),
    }
    for label, scores in patterns.items():
        x = torch.from_numpy(scores)
        gpu_x = x.cuda()
        for largest, sorted_ in ((True, True), (False, True), (True, False), (False, False)):
            args = (x, 64, -1, largest, sorted_)
            gpu_args = (gpu_x, *args[1:])
            ref = OPERATOR(*gpu_args)
            assert all(torch.equal(a.detach().cpu().view(torch.uint8), b.detach().cpu().view(torch.uint8))
                       for a, b in zip(ref, OPERATOR(*gpu_args))), label
            recorder.add(f'{label}_{int(largest)}{int(sorted_)}', args, {}, ref, OPERATOR(*args),
                         kind='independent', pattern=label, cuda_repeat_exact=True)


def kernels(scores):
    x = torch.from_numpy(scores).cuda()
    OPERATOR(x, 64, 0)
    torch.cuda.synchronize()
    try:
        with torch.profiler.profile(activities=[torch.profiler.ProfilerActivity.CUDA]) as prof:
            OPERATOR(x, 64, 0)
            torch.cuda.synchronize()
        return [dict(name=e.name, device=str(e.device_type)) for e in prof.events() if e.device_type == torch.autograd.DeviceType.CUDA]
    except RuntimeError as exc:
        return dict(profiler_error=str(exc))


def main():
    cfgdir = SRC/'configs'
    lock = read(OLD/'NATIVE_DEV_LOCK.json')
    assert os.sched_getaffinity(0) == {int(os.environ['WALKER_CPU'])}
    route = {int(r['event']): (r['name'], int(r['step'])) for r in csv.DictReader((OLD/'EVENTS.csv').open())}
    original = {r['event']: r for r in map(json.loads, (OLD/'native_output/events.jsonl').open()) if r['name'] == OP}
    case = read(cfgdir/'TD_SCENARIO.json')
    assert case['seed'] == lock['seed'] == 119 and len(original) == 12
    case['steps'] = lock['steps_from_reset']
    assert torch.version.git_version == 'e2d141dbde55c2a4370fac5165b0561b6af4798b'
    assert torch.cuda.device_count() == 1
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.use_deterministic_algorithms(True)
    set_seed(case['seed'])
    checkpoint = ROOT/case['checkpoint']
    assert sha(checkpoint) == case['checkpoint_sha256']
    cfg = load_cfg(case['task'], checkpoint, False)
    cfg.seed = case['seed']
    make_env(cfg)
    agent = TDMPC2(cfg)
    agent.load(torch.load(checkpoint, map_location='cpu', weights_only=True))
    mode = CommonFP32Reference(read(cfgdir/'effective_A.json')['effective'], case['quality'])
    recorder = Recorder()
    capture = Capture(agent, mode, route, recorder, original)
    result = run_prefix(agent, cfg, case, capture=capture, step_observer=mode.observe)
    expected = read(SRC/'raw/P2/walker_119/trace.json')
    expected['steps'] = expected['steps'][:2]
    paired = compare_passes(expected, result, 0., 0.)
    save(OUT/'source_parity.json', paired)
    assert paired['pass'] and paired['bitwise_rollout_match'] and not mode.failures
    assert len(capture.rows) == len(route) and set(r['event'] for r in recorder.rows) == set(original)
    probes(recorder)
    with (OUT/'topk_raw.npz').open('xb') as f:
        np.savez_compressed(f, **recorder.bank)
    save(OUT/'cases.json', dict(walker_seed=119, independent_seed=602719,
                                 torch=torch.__version__, torch_commit=torch.version.git_version,
                                 torch_cuda=torch.version.cuda, gpu=torch.cuda.get_device_name(0),
                                 cpu=int(os.environ['WALKER_CPU']), routed_events=len(route),
                                 checkpoint_sha256=case['checkpoint_sha256'], cases=recorder.rows))
    save(OUT/'kernels.json', kernels(recorder.bank['event_425_scores']))


if __name__ == '__main__':
    main()
