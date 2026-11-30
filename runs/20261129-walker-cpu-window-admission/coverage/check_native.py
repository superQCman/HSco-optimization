"""Independently match the native per-call diagnostics to the complete dev prefix."""
import csv
import json
import sys
from collections import Counter,defaultdict
from pathlib import Path
HERE=Path(__file__).resolve().parent

def check(src,out):
    with (HERE/'EVENTS.csv').open() as f: expect={int(r['event']):r for r in csv.DictReader(f) if r['route']=='CPU'}
    actual=[json.loads(line) for line in (src/'events.jsonl').read_text().splitlines()]
    assert [r['event'] for r in actual]==list(expect)
    assert json.loads((src/'source_parity.json').read_bytes())['pass']
    counts=Counter(); split=defaultdict(Counter);bad=[]
    for r in actual:
        e=expect[r['event']];assert (r['step'],r['name'])==(int(e['step']),e['name'])
        state=r['state'];counts[state]+=1;split[r['name']][state]+=1
        if state not in {'bitwise','within_tolerance','allocation_only'}:bad.append(r)
        if 'source_sha' in r:
            assert (r['source_sha']==r['native_sha'])==r['bytes_equal']
            assert 0<=r['values_outside']<=r['values']
            if r['bytes_equal']:assert r['values_outside']==0
    rep=json.loads((src/'status.json').read_bytes()); assert dict(counts)==rep['cpu_differentials']
    with (out/'NATIVE_BY_OPERATOR.csv').open('x') as f:
        w=csv.writer(f); keys=sorted(counts); w.writerow(['name','calls',*keys]);w.writerows([name,sum(c.values()),*[c[k] for k in keys]] for name,c in sorted(split.items()))
    first={}
    for r in bad:first.setdefault(r['name'],r['event'])
    data={'total_cpu_calls':len(actual),'by_state':dict(counts),'first_nonpass_by_op':first,'failed_calls':len(bad),'input_condition':'source supplies fresh, real arguments for every invocation; no target CPU window admitted'}
    with (out/'NATIVE_AUDIT.json').open('x') as f:json.dump(data,f,indent=2)
    print(data)
if __name__=='__main__':check(HERE/'native_output',Path(sys.argv[1]) if len(sys.argv)>1 else HERE)
