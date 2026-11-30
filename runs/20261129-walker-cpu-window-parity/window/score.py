"""Read both completed independent executions, compare without altering either prediction/rollout."""
import json
import sys
from collections import Counter
from pathlib import Path
import numpy as np

HERE=Path(__file__).resolve().parent
ARCHIVE=HERE.parents[1]/'20261129-wm-chiplet-shared-path-validation'
BRANCH=('step','reason','path','cursor_before','plan_before','plan_step','cursor_after')
FLOAT=('observation','action','next_observation','reward')

def read(p):return json.loads(p.read_bytes())
def rows(p):return [json.loads(l) for l in p.read_text().splitlines()]
def differences(candidate,ref,atol,rtol):
    a=np.asarray(candidate);b=np.asarray(ref)
    if a.shape!=b.shape or not (np.isfinite(a).all() and np.isfinite(b).all()):return dict(passed=False,exact=False,max_abs=None)
    return dict(passed=bool(np.allclose(a,b,rtol=rtol,atol=atol)),exact=bool(np.array_equal(a,b)),max_abs=float(np.max(np.abs(a-b),initial=0)))

def source_checks():
    prior=read(ARCHIVE/'raw/P2/walker_119/trace.json');oracle=read(HERE/'source/rollout.json');scalls=rows(HERE/'source/calls.jsonl');refstat=read(HERE/'source/route.json')
    assert prior['initial_state']==oracle['initial_state'] and len(oracle['steps'])==2 and not refstat['npu']['gemms_out_of_tolerance']
    for past,current in zip(prior['steps'],oracle['steps']):
        for key in (*BRANCH,*FLOAT,'deviation','sensitivity','threshold','reference_checks'): assert past[key]==current[key],key
    expect=[json.loads(l) for l in (ARCHIVE/'raw/P2/walker_119/aten_calls.jsonl').open() if 'aten.' in l];expect=[r for r in expect if r['logical_step']<2 and r['name'].startswith('aten.')]
    assert [(r['step'],r['capture_event'],r['name']) for r in scalls]==[(r['logical_step'],r['event_id'],r['name']) for r in expect]
    return oracle,scalls

def score(dir):
    oracle,scalls=source_checks(); target=read(dir/'rollout.json');tcalls=rows(dir/'calls.jsonl');route=read(dir/'route.json')
    assert target['initial_state']==oracle['initial_state'] and len(target['steps'])==2 and route['kind']=='target'
    steps=[]
    for o,t in zip(oracle['steps'],target['steps']):
        record={k:differences(t[k],o[k],1e-4,1e-4) for k in FLOAT};record['branch_exact']=all(o[k]==t[k] for k in BRANCH)
        record['reason']=t['reason'];record['monitor_values']={k:None if o[k] is None and t[k] is None else ([o[k],t[k]] if o[k] is None or t[k] is None else differences(t[k],o[k],1e-4,1e-4)) for k in ('deviation','sensitivity','threshold')}; steps.append(record)
    oracle_seq=[(r['step'],r['ordinal'],r['stage'],r['name'],r['route']) for r in scalls];target_seq=[(r['step'],r['ordinal'],r['stage'],r['name'],r['route']) for r in tcalls]; aligned=oracle_seq==target_seq
    details=[]; classes=Counter(); offsets=[]; geometries=0
    if aligned:
        with np.load(HERE/'source/selection_and_rng.npz') as src, np.load(dir/'selection_and_rng.npz') as tgt:
            for o,t in zip(scalls,tcalls):
                if (o['inputs'],o['outputs'])!=(t['inputs'],t['outputs']):geometries+=1
                assert o['checks']==t['checks']; prefix=f"{o['step']}_{o['ordinal']}_"
                if 'rng_offsets' in o:offsets.append((o['rng_offsets'],t['rng_offsets']))
                for name in o['checks']:
                    a,b=tgt[prefix+name],src[prefix+name]; integer=b.dtype.kind in 'iub'; absolute=0 if integer else 1e-4; diff=differences(a,b,absolute,absolute)
                    classes[o['name'],name,'pass' if diff['passed'] else 'fail']+=1
                    if not diff['passed']:
                        mismatch=np.flatnonzero(~np.isclose(a,b,rtol=absolute,atol=absolute));j=int(mismatch[0]);details.append({'source_event':o['capture_event'],'step':o['step'],'op':o['name'],'field':name,'outside':len(mismatch),'count':int(b.size),'first':j,'reference':b.flat[j].item(),'live':a.flat[j].item(),'max_abs':diff['max_abs']})
    function=all(s['branch_exact'] and all(s[k]['passed'] for k in FLOAT) for s in steps)
    return {'initial_state_exact':True,'window_function_within_scenario_tolerance':function,'steps':steps,'operator_sequence_exact':aligned,'live_operator_count':len(tcalls),'source_operator_count':len(scalls),'geometry_mismatches':geometries if aligned else None,'live_npu_GEMMs':route['npu']['gemm_comparisons'],'exact_rng_counter_transitions':sum(a==b for a,b in offsets),'tested_rng_transitions':len(offsets),'all_logged_discrete_selections_match':not any(d['field']=='indices' or d['field'].startswith('indices_') or (d['op']=='aten.randperm.default' and d['field']=='sample') for d in details) if aligned else None,'by_check':{'|'.join(k):v for k,v in classes.items()},'discrepancies':details,'timing_reference':False}
if __name__=='__main__':
    if sys.argv[1]=='source':print('source matches archive, calls:',len(source_checks()[1]));sys.exit()
    print(json.dumps(score(Path(sys.argv[1])),indent=2))
