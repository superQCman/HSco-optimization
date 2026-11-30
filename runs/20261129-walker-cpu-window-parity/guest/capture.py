"""Bounded seed119 capture of NPU fixtures and comparison-only CPU evidence."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import time

import torch
sys.path[:0] = ['/reference/model_snapshot', '/shared/tools']
from capture_reference import initialize
from capture_common_fp32 import CommonFP32Reference, PairedOperatorCapture, compare_passes
from capture_td import run_prefix, tensors, write_json

OUT = Path('/out')
SHARED = Path('/shared')
CASE = SHARED/'configs/TD_SCENARIO.json'
PRIOR = SHARED/'raw/P2/walker_119'
STOP = 221
DIAGNOSTICS = {6, 7, 12, 35, 46, 58, 76, 94, 105, 135, 153, 164, 176, 187, 198, 201, 202, 217, 219}


def read(path):
    return json.loads(path.read_bytes())


class Capture(PairedOperatorCapture):
    def __init__(self, agent, mode):
        super().__init__(agent, mode)
        self.records = {}
        self.files = set()
        self.nbytes = 0

    def payload(self, t, role):
        assert t.dtype == torch.float32
        data = t.detach().cpu().contiguous().numpy().tobytes()
        digest = hashlib.sha256(data).hexdigest()
        key = role, digest
        if key not in self.files:
            self.nbytes += len(data)
            assert self.nbytes <= 64 << 20
            (OUT/role/(digest+'.bin')).write_bytes(data)
            self.files.add(key)
        return {'role':role, 'sha256':digest, 'bytes':len(data), 'shape':list(t.shape),
                'stride':list(t.stride()), 'offset':t.storage_offset()}

    def execute(self, func, args, kwargs):
        e = len(self.rows)
        name = str(func)
        if e <= STOP:
            data = [t for t in tensors((args, kwargs))]
            if name == 'aten.addmm.default':
                inputs = [self.payload(t,'compare' if i==1 else 'input') for i,t in enumerate(data)]
            else:
                # Only needed for initial-state (checkpoint/runtime literal) discovery offline.
                inputs = [self.payload(t,'input') if name in {
                    'aten._to_copy.default','aten.t.default','aten.lift_fresh.default'} or
                    name=='aten.native_layer_norm.default' and i!=0 or
                    e in (30, 34) and t.dim()==0 else None for i,t in enumerate(data)]
        out = super().execute(func,args,kwargs)
        if e <= STOP:
            role = 'mailbox' if name=='aten.addmm.default' else 'compare' if e in DIAGNOSTICS else None
            snapshots = [self.payload(t,role) for t in tensors(out)] if role else []
            self.records[e] = {'name':name, 'inputs':inputs,'outputs':snapshots}
        return out


def main():
    start = time.monotonic()
    case = dict(read(CASE),steps=1)
    assert case['seed']==119 and torch.cuda.device_count()==1
    for role in ('input','mailbox','compare'):
        (OUT/role).mkdir()
    agent,cfg = initialize(case)
    mode = CommonFP32Reference(read(SHARED/'configs/effective_A.json')['effective'],case['quality'])
    capture = Capture(agent,mode)
    replay = run_prefix(agent,cfg,case,capture=capture,step_observer=mode.observe)
    prior = read(PRIOR/'trace.json')
    prior['steps'] = prior['steps'][:1]
    paired = compare_passes(prior,replay,0.,0.)
    assert paired['pass'] and paired['bitwise_rollout_match'] and not mode.failures, paired
    with (PRIOR/'aten_calls.jsonl').open() as f:
        for idx,row in enumerate(capture.rows):
            assert row==json.loads(next(f)), idx
    assert str(capture.rows[STOP]['name'])=='aten.addmm.default'
    write_json(OUT/'capture.json', {'seed':119, 'raw_rows_checked':len(capture.rows),
        'snapshots':capture.records,'last_event':STOP,'source_parity':paired,'unique_bytes':capture.nbytes,
        'source_wall_s':time.monotonic()-start})
    print('source parity',len(capture.rows),'events;',capture.nbytes,'unique bytes',flush=True)


if __name__ == '__main__':
    main()
