"""In the pinned offline image, reproduce the two source steps and materialize the locked prefix only."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import time

import torch
sys.path.insert(0, '/reference/model_snapshot')
sys.path.insert(0, '/shared/tools')
from capture_reference import initialize
from capture_common_fp32 import CommonFP32Reference, PairedOperatorCapture, compare_passes
from capture_td import run_prefix, tensors, write_json

HERE = Path('/pilot')
SHARED = Path('/shared')
SOURCE = SHARED / 'raw/P2/walker_119'


def read(path):
    return json.loads(path.read_bytes())


class PrefixCapture(PairedOperatorCapture):
    def __init__(self, agent, mode, path, stop):
        super().__init__(agent, mode)
        self.path = path
        self.stop = stop
        self.caught = {}
        self.rng = None

    def payload(self, tensor):
        data = tensor.detach().cpu().contiguous().numpy().tobytes()
        digest = hashlib.sha256(data).hexdigest()
        out = self.path / (digest + '.bin')
        if not out.exists():
            out.write_bytes(data)
        return {'sha256': digest, 'bytes': len(data), 'shape': list(tensor.shape),
                'stride': list(tensor.stride()), 'offset': tensor.storage_offset(),
                'dtype': str(tensor.dtype)}

    def execute(self, func, args, kwargs):
        event = len(self.rows)
        if event == self.stop:
            assert str(func) == 'aten.randn_like.default'
            before_cpu = torch.get_rng_state()
            before_cuda = torch.cuda.get_rng_state()
            result = super().execute(func, args, kwargs)
            self.rng = {k: hashlib.sha256(bytes(v.tolist())).hexdigest() for k, v in
                        [('cpu_before', before_cpu), ('cpu_after', torch.get_rng_state()),
                         ('cuda_before', before_cuda), ('cuda_after', torch.cuda.get_rng_state())]}
            return result
        if event > self.stop:
            return super().execute(func, args, kwargs)
        ins = [self.payload(t) for t in tensors((args, kwargs))]
        result = super().execute(func, args, kwargs)
        # empty() has no defined initial contents; capture its metadata via self.rows only.
        outs = [] if str(func) == 'aten.empty.memory_format' else [self.payload(t) for t in tensors(result)]
        self.caught[event] = {'name': str(func), 'inputs': ins, 'outputs': outs}
        return result


def main():
    started = time.perf_counter()
    lock = read(HERE / 'PILOT_LOCK.json')
    assert lock['source_capture']['steps'] == [0, 1]
    stop = lock['executed_prefix']['past_last_event']
    case = read(SHARED / 'configs/TD_SCENARIO.json')
    assert case['seed'] == lock['seed']
    mode = CommonFP32Reference(read(SHARED / 'configs/effective_A.json')['effective'], case['quality'])
    case = copy.deepcopy(case)
    case['steps'] = len(lock['source_capture']['steps'])
    path = HERE / 'raw/source'
    path.mkdir(exist_ok=False)
    agent, cfg = initialize(case)
    capture = PrefixCapture(agent, mode, path, stop)
    replay = run_prefix(agent, cfg, case, capture=capture, step_observer=mode.observe)
    prior = read(SOURCE / 'trace.json')
    prior['steps'] = prior['steps'][:case['steps']]
    paired = compare_passes(prior, replay, 0., 0.)
    assert paired['pass'] and paired['bitwise_rollout_match'] and not mode.failures, paired
    assert capture.rng['cpu_before'] == capture.rng['cpu_after']
    assert capture.rng['cuda_before'] != capture.rng['cuda_after']
    with (SOURCE / 'aten_calls.jsonl').open() as f:
        for idx, row in enumerate(capture.rows):
            archived = json.loads(next(f))
            assert row == archived, (idx, row, archived)
    write_json(path / 'capture.json', {'comparison': paired, 'raw_rows_checked': len(capture.rows),
               'pitch': capture.rows[:stop + 1], 'tensors': capture.caught, 'first_rng': capture.rng,
               'step_digest': [step['reference_checks'] for step in replay['steps']],
               'step_branch': [step['reason'] for step in replay['steps']],
               'source_measurement_kind': 'CUDA oracle only; captured outputs are not target CPU inputs except checkpoint/external payload and NPU returns',
               'source_closed_loop_wall_s': replay['closed_loop_source_wall_s'], 'capture_wall_s': time.perf_counter() - started})
    print('Paired source identity:', len(capture.rows), 'raw events; snapshotted', len(capture.caught), 'operators')


if __name__ == '__main__':
    main()
