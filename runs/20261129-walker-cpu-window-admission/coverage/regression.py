"""Recompute archived fast/tie/slow decisions (only); never fit on these targets."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE=Path(__file__).resolve().parent
RUNS=HERE.parents[1]
OLDER={137:'efficiency',139:'queue-boundary',151:'row-state'}

def change(a,b):
    return (a-b)/max(a,b)

def rank(a,b):
    x=change(a,b); return 0 if abs(x)<=.01 else (1 if x>0 else -1)

def load(p):
    with p.open(newline='') as f: return list(csv.DictReader(f))

def check(out):
    summary={};miss=[];pins={}
    for seed,suffix in OLDER.items():
        d=RUNS/('20261129-wm-chiplet-cpu-fusion-'+suffix)/('closeout' if seed==151 else 'derived')
        points=load(d/'POINTS.csv');pairs=load(d/'PAIRS.csv'); by={(p['case'],p['sq']):p for p in points}; assert len(by)==len(points)
        for p in [d/'POINTS.csv',d/'PAIRS.csv']:pins[str(p.relative_to(RUNS.parent))]=hashlib.sha256(p.read_bytes()).hexdigest()
        hist=Counter();group=Counter()
        for row in pairs:
            a,b=(by[row['case'],row[q]] for q in ('q1','q2'))
            v={k:rank(float(a[k]),float(b[k])) for k in ('gem5','fused','pure')}; assert all(v[k]==int(row[k]) for k in v)
            hist.update(['ok' if v['fused']==v['gem5'] else 'wrong']); group.update([row['family']]);
            if v['fused']!=v['gem5']:
                miss.append([seed,a['step'],row['case'],row['family'],a['rows'],row['q1'],row['q2'],a['gem5'],b['gem5'],a['fused'],b['fused'],v['gem5'],v['fused']])
        summary[str(seed)]={'points':len(points),'pair_counts':dict(hist),'family_pairs':dict(group),'complete':seed!=151}
        if seed==151:continue
        entry=d/'ENTRY_REFERENCE.json'; tree=json.loads(entry.read_bytes());pins[str(entry.relative_to(RUNS.parent))]=hashlib.sha256(entry.read_bytes()).hexdigest()
        for key in ('shared','split'):
            l,h=(tree[key][q] for q in ('4','32')); gv=rank(l['cycles'],h['cycles']); fv=rank(l['sealed_predictions']['fused'],h['sealed_predictions']['fused']); assert l['layout_matches'] and h['layout_matches']
            summary[str(seed)][key+'_entry']={'gem5':gv,'fused':fv,'cycles':[l['cycles'],h['cycles']]}
    with (out/'REGRESSION_ERRORS.csv').open('x') as f:
        w=csv.writer(f);w.writerow(('seed','step','case','family','rows','q1','q2','gem5_q1','gem5_q2','fused_q1','fused_q2','actual','prediction'));w.writerows(miss)
    with (out/'REGRESSION.json').open('x') as f:json.dump(dict(scope='old published blind scores independently reclassified from archived cycles; not fresh generalized evidence',by_seed=summary,input_sha256=pins),f,indent=2)
    print(summary)
if __name__=='__main__':check(HERE)
