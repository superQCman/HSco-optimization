"""Release-level readback. No gem5, CUDA or development launches are made."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
here=Path(__file__).resolve().parent
w=here/'window'
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    counts={}
    for folder,fn in [('rng','SHA256SUMS'),('selection','SHA256SUMS'),('guest','ARTIFACTS.sha256'),('probe','MANIFEST.sha256')]:
        d=here/folder; records=(d/fn).read_text().splitlines()
        for line in records:
            h,file=line.split(None,1);assert sha(d/file)==h,(folder,file)
        counts[folder]=len(records)
    for d in [w/'source',*[w/f'target{i}' for i in range(1,5)]]:
        for line in (d/'seal.sha256').read_text().splitlines():
            h,p=line.split(None,1);p=Path(p); saved=d/p.name
            assert (saved.exists() and sha(saved)==h) or sha(p)==h,p
    reg=read(here/'rng/attempt-01/result.json');assert reg['pass_']; seeds=[(r['label'],r['values'],r['values_outside']) for r in reg['reports'] if r['kind']=='genuine']
    assert seeds==[('walker-119',143336,0),('walker-381217',143336,0)]
    phases=[]
    for i in range(1,5):
        p=w/f'target{i}';r=read(p/'SCORE.json');c=read(p/'CHOICES.json');s=read(p/'rollout.json');ref=read(w/'source/rollout.json');assert all(r['steps'][j]['branch_exact'] and r['steps'][j]['action']['max_abs']==max(abs(a-b) for a,b in zip(s['steps'][j]['action'],ref['steps'][j]['action'])) for j in (0,1));assert r['operator_sequence_exact'] and r['geometry_mismatches']==0 and r['live_operator_count']==3702 and r['live_npu_GEMMs']==340
        assert r['exact_rng_counter_transitions']==r['tested_rng_transitions']==46
        assert not r['window_function_within_scenario_tolerance'] and all(not iteration['different_members'] for step in c for iteration in step['iterations'])
        assert c[1]['final_slots']==[25,25] and c[1]['iterations'][-1]['chosen_if_final']==[417,232]
        phases.append(dict(attempt=i,two_step_function_pass=r['window_function_within_scenario_tolerance'],action_max_abs=[step['action']['max_abs'] for step in r['steps']],live_topk_order_failures=r['by_check']['aten.topk.default|indices|fail']))
    guest=read(here/'guest/RESULTS.json');smoke=read(here/'guest/smoke/RESULTS.json');assert not guest['sim_exit_pass'] and smoke['complete'] and smoke['e65_checked_full_numeric_error']['pass'];clock=smoke['transition_marker'];assert (clock['end_tick']-clock['start_tick'])//500==sum(clock[k] for k in ('CPU_groups_cycles','substitute_mailbox_visibility_cycles','marker_export_and_anchor_edges_cycles'))==clock['cycles']
    prob=read(here/'probe/derived/readback.json');assert prob['new_gem5_successes']==0 and all(n is None for n in prob['q_roi_cycles'].values())
    print(json.dumps({'status':'partial; RNG and matched-input topk qualified, two-step live actions not admitted','archive_manifest_entries':counts,'rng_development':seeds,'live_development':phases,'SQ32_checkpoint_transition_cycles_not_whole_window':clock['cycles'],'SQ23_24_25_new_verified_points':0,'new_blind_window_references':0,'planned_blind_window_references':10,'timing_MAPE':None,'same_quality_speedup':None,'P3_cpu_parameters_changed':False,'P4_CPU_closed':False},indent=2))
if __name__=='__main__':main()
