"""Read-only aggregate check. Fail closed on non-comparable evidence; print status JSON."""
import base64
import csv
import hashlib
import json
import struct
from collections import Counter
from pathlib import Path

D=Path(__file__).resolve().parent
C,F,P=(D/s for s in ('coverage','functional','probe'))
def read(p):return json.loads(p.read_bytes())
def sha(b):return hashlib.sha256(b).hexdigest()

with (C/'EVENTS.csv').open() as f: rows=list(csv.DictReader(f))
assert [int(r['event']) for r in rows]==list(range(3730))
assert [r['event'] for r in rows if r['name']=='action_ready']==['1857','3729']
routes=Counter(r['route'] for r in rows); assert routes==read(C/'COVERAGE.json')['routing']
cpu={int(r['event']):r for r in rows if r['route']=='CPU'}
obs=[json.loads(l) for l in (C/'native_output/events.jsonl').read_text().splitlines()]
assert [r['event'] for r in obs]==list(cpu)
assert read(C/'native_output/source_parity.json')['pass']; audit=read(C/'NATIVE_AUDIT.json')
assert Counter(r['state'] for r in obs)==audit['by_state']; assert len(audit['first_nonpass_by_op'])==5
source=read(F/'raw/source/capture.json'); assert source['comparison']['pass'] and source['raw_rows_checked']==len(rows)
first=source['first_rng']; scenario=D.parent/'20261129-wm-chiplet-shared-path-validation/raw/P2/walker_119/trace.json'
raw_state=base64.b64decode(read(scenario)['initial_state']['torch_cuda_rng'],validate=True)
assert struct.unpack('<QQ',raw_state)==(119,0) and sha(raw_state)==first['cuda_before']
assert sha(struct.pack('<QQ',119,4))==first['cuda_after'] and first['cpu_before']==first['cpu_after']
v=read(F/'paired_checks.json'); snap=(F/'raw/native.bin').read_bytes()
assert snap==(F/'raw/sq32/stdout.bin').read_bytes() and sha(snap)==v['gem5_snapshot_sha256']
clock=read(F/'raw/sq32/clock.json'); assert clock['exit_cause']=='exiting with last active thread context'
assert clock['sq']==32 and clock['period_ticks']==500
markers=clock['markers'];assert len(markers)==26
assert [(m['kind'],m['id']) for m in markers]==[('workbegin',0)]+[(k,i) for i in range(1,12) for k in ('workbegin','workend')]+[('workend',0),('workbegin',12),('workend',12)]
t=[m['tick'] for m in markers];assert t==sorted(t) and all(x%500==0 for x in t)
span=lambda a,b:(t[b]-t[a])//500
work=sum(span(2*i-1,2*i) for i in range(1,12,2));vis=sum(span(2*i-1,2*i) for i in range(2,12,2));edge=sum(span(2*i,2*i+1) for i in range(12));window=span(0,23)
assert work+vis+edge==window and [work,vis,edge,window]==[v['gem5_CPU_cycles'][k] for k in ('CPU_groups','NPU_payload_visibility_groups','unassigned_inter_marker_edges','window')]
assert all(r['return_payload']['bitwise_equal'] and r['activation_vs_captured_request']['max_tolerance_fraction']<=1 for r in v['npu_requests'])
probe=read(P/'derived/summary.json'); q=probe['q_results'][0]
assert read(P/'raw/sq23/receipt.json')['returncode']==1 and not q['verified_gem5_output']
assert q['roi_cycles']==(q['end_tick']-q['begin_tick'])//500==q['full_roi_stats']['system.cpu.numCycles']
assert all(x['roi_cycles'] is None for x in probe['q_results'][1:]) and not probe['capacity_ranking_available']
assert all(not (P/f'raw/sq{x}/attempt.json').exists() for x in (24,25))
print(json.dumps({'decision':'development partial: no blind admission, do not close P4 CPU',
 'source_dev':{'seed':119,'complete_source_steps':2,'events':len(rows),'routing':routes,'native_isolated_cpu_calls':audit['by_state']},
 'native_gem5_prefix':{'source_span_inclusive':[0,34],'SQ':32,'cpu_group_cycles':work,'stub_visibility_cycles':vis,'edge_cycles':edge,'outer_cycles':window,'physical_npu_wait':None,'marker_only_outside_window':span(24,25),'verified_output_bytes':len(snap),'verified_npu_requests':len(v['npu_requests']),'initial_cuda_rng_seed':119,'first_rng_device_offset_before_after':[0,4]},
 'module_dev':{'seed':149,'case':probe['case'],'q23_cycles_incomplete_output':q['roi_cycles'],'q23_exit':1,'q24_q25':'not started; stop rule'},
 'formal_acceptance':{'full_target_CPU_steps':0,'blind_reference_runs':0,'planned_reference_runs':10,'cold_speed_ratio':None,'window_mape':None,'window_choice_loss':None,'P3_parameter_admission':False,'Concorde_increment':'not tested in new domain'},'old_151':'not resumed by this round'},indent=2))
