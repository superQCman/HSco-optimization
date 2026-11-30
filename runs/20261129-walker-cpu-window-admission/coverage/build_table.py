"""Classify, but do not estimate time for, all events in the fixed dev prefix."""
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SRC = ROOT / 'runs/20261129-wm-chiplet-shared-path-validation'
LIB = ROOT / 'runs/20261127-wm-chiplet-p3-replay/model_snapshot'
sys.path.insert(0, str(LIB))
from mapping import gemm, digest
from cpu_cost import cpu_work
from signatures import rollout_bytes


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build(dest):
    raw = SRC/'raw/P2/walker_119'
    ir = read(SRC/'workloads/tdmpc2_adarep/logical_ir.json')
    pins = read(SRC/'derived/NEW_WALKER_IR_SEAL.json')['pins']
    assert all(sha(ROOT/k) == v for k, v in pins.items())
    assert all(sha(raw/k) == v for k, v in ir['metadata']['raw_sha256'].items())
    steps = read(raw/'trace.json')['steps'][:2]
    for rollout in ('t0.json','B_rollout.json'):
        assert rollout_bytes(read(raw/rollout)['steps'][:2]) == rollout_bytes(steps)
    for label in 'AB':
        cfg = read(SRC/f'configs/effective_{label}.json'); assert cfg['effective_config_hash'] == digest(cfg['effective'])
        assert cfg['effective']['policy']['cpu_threads'] == cfg['effective']['hardware']['cpu_cores'] == 1
    nodes = [n for n in ir['nodes'] if n['logical_step'] in (0,1)]
    objs = {x['object_id']:x for x in ir['objects']}; groups = Counter(); totals = Counter()
    methods = {i:r['method'] for r in ir['model_calls'] if r['logical_step'] in (0,1) for i in range(r['first_event'],r['past_last_event'])}
    with (raw/'aten_calls.jsonl').open() as trace, (dest/'EVENTS.csv').open('x') as f:
        writer = csv.writer(f); writer.writerow(('event','step','stage','model_method_if_any','route','family','name','dependencies','inputs_object_version','outputs_object_version','retired_objects','scalar_literals','source_logical_read_bytes','source_logical_write_bytes','reference_status'))
        for i, n in enumerate(nodes):
            src = json.loads(next(trace)); assert i == n['event_id'] and n['reference_event_ids'] == [i]
            assert all(n[k] == v for k,v in src.items()) and all(0<=d<i for d in n['dependencies'])
            kind = n['name']; step = n['logical_step']; ib = ob = None
            inp=n.get('inputs',[n['input']] if 'input' in n else []); out=n.get('outputs',[n['output']] if 'output' in n else [])
            assert all(v['object'] in objs for v in inp+out)
            if not kind.startswith('aten.'):
                route = 'boundary/control'; family = kind; status='marker: check actual controller work, not free service'
            elif gemm(kind, [(v['shape'],v['dtype']) for v in inp], n['scalars']):
                family='gemm'; route='NPU'; status='external producer: CPU submit/return still required'
            else:
                family,_,ib,ob=cpu_work(n); route='CPU'; status='source mapped; target cycle requires continuous executable'
            groups[(route,family,kind,step)] += 1; totals[route] += 1
            versions=lambda vs:';'.join(f"{v['object']}:{v['version']}" for v in vs)
            writer.writerow((i,step,n['stage'],methods.get(i,''),route,family,kind,','.join(map(str,n['dependencies'])),versions(inp),versions(out),','.join(map(str,n.get('free',[]))),','.join(map(str,n['scalar_literals'])),ib,ob,status))
        assert json.loads(next(trace))['logical_step'] == 2
    with (dest/'FAMILIES.csv').open('x') as f:
        w=csv.writer(f); w.writerow(('route','family','operator','step0','step1','total'))
        for a,b,c in sorted({k[:3] for k in groups}):
            counts=[groups[a,b,c,i] for i in range(2)];w.writerow((a,b,c,*counts,sum(counts)))
    for i in (0,1):
        roi=[n for n in nodes if n['logical_step']==i]; names=[n['name'] for n in roi]
        assert names.count('observation_ready')==names.count('action_ready')==1 and names[-1]=='action_ready'
        assert all(name=='retire_storage' for name in names[:names.index('observation_ready')])
        assert sum(n['name'].startswith('aten.') for n in roi)==steps[i]['reference_checks']['aten_calls']
    report={'source_scope':'all source events, not timing predictions; logical bytes are not traffic', 'seed':119,'steps':[0,1],'reasons':[r['reason'] for r in steps],'source_events':len(nodes),'source_ATen_cpu_by_step':[sum(v for (a,b,c,s),v in groups.items() if a=='CPU' and s==i) for i in (0,1)],'unique_cpu_overloads':len({k[2] for k in groups if k[0]=='CPU'}),'routing':dict(totals),'first_rng_event':next(n['event_id'] for n in nodes if n['name']=='aten.randn_like.default'),'hashed_evidence':{str(path.relative_to(ROOT)):sha(path) for path in (SRC/'derived/NEW_WALKER_IR_SEAL.json',LIB/'mapping.py',LIB/'cpu_cost.py',SRC/'configs/effective_A.json',SRC/'configs/effective_B.json',Path(__file__))},'status':'source_inventory_complete; continuous_CPU_time_not_inferred'}
    (dest/'COVERAGE.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':
    build(Path(sys.argv[1]) if len(sys.argv)>1 else HERE)
