"""Bounded-memory alternative for summarizing trace records; verified offline, not a gem5 listener."""
import csv
import gzip
import json
import struct
import sys
from collections import Counter
from itertools import groupby
from pathlib import Path

P=Path(__file__).resolve().parents[1]
REC=struct.Struct('<QQQQIHBB')
THIN=frozenset('BQCHMA')  # preserve exact occupancy, store commit+markers, and request evidence
MAX_PENDING=256
LATENCY_MAX_TICKS=1000000


def read(path):
    with gzip.open(path,'rb') as f:
        while block:=f.read(REC.size*1024):
            yield from REC.iter_unpack(block)


def main():
    q=int(sys.argv[1]) if len(sys.argv)>1 else 23
    r=next(r for r in json.loads((P/'derived/summary.json').read_text())['q_results'] if r['q']==q)
    t=r['trace']; beg=r['begin_tick']; end=t['last_complete_prefix_sample_tick']; interval=500
    identity=json.loads((P/'raw/guest/identity.json').read_text())
    p1,pc,p2=(int(identity[k],16) for k in ('pass1_pc','row_pc','pass2_pc'))
    order=[('pass1',p1)]+[(f'pass1_row{i}',pc) for i in range(1,25)]+[('pass2',p2)]+[(f'pass2_row{i}',pc) for i in range(1,25)]
    nmark=0; segment=[]; start=beg; part=Counter(); kinds=Counter(); occ=Counter(); latency=Counter(); pending={}; max_pending=0
    total=0; thin=0; matched=0; no_key=0; current_tick=beg
    for tt,batch in groupby(read(P/'raw'/f'sq{q}'/'roi_trace.bin.gz'),key=lambda r:r[0]):
        if tt>end: break
        assert tt>=current_tick
        current_tick=tt; qs=0; retired=0; trig=None
        for tick,seq,addr,req,sz,sq,aux,code in batch:
            kind=chr(code); total+=1; kinds[kind]+=1; part[kind]+=1; thin+=kind in THIN
            if kind=='Q':
                assert tt==beg+(kinds['Q']*interval)
                qs+=1; occ[sq]+=1; part['sq_full']+=sq==q
            elif kind in 'CR':
                retired+=1
                if kind=='C' and not aux and addr in {p1,pc,p2}:
                    label,p=order[nmark]; assert addr==p and trig is None
                    trig=label; nmark+=1
            elif kind in 'HM':
                assert len(pending)<MAX_PENDING and req not in pending and req
                pending[req]=(tt,kind,seq,addr,sz); max_pending=max(max_pending,len(pending))
            elif kind=='A':
                if req:
                    a,k,s,p,n=pending.pop(req); assert (s,p,n)==(seq,addr,sz) and tt>=a
                    latency[k,min(tt-a,LATENCY_MAX_TICKS)]+=1; matched+=1; part['paired']+=1
                else: no_key+=1
        if qs:
            assert qs==1
            part['zero_retire']+=retired==0
        if trig is not None or tt==end:
            keys=('Q','H','M','A','paired','C','R','sq_full','zero_retire')
            segment.append(dict(end_marker=trig or ('trace_prefix_end' if t['cap_hit'] else 'workend'),begin_tick=start,end_tick=tt,
                                cycles=(tt-start)//interval,**{k:part[k] for k in keys}))
            start=tt; part.clear()
    assert sum(x['cycles'] for x in segment)==t['complete_prefix_cycles']
    assert sum(x['Q'] for x in segment)==t['complete_prefix_cycles']
    assert {str(k):v for k,v in occ.items()}==t['post_tick_sq_occupancy_hist']
    assert dict(kinds)==t['event_count_by_kind'] and matched==t['matched_accept_receipt']
    assert len(pending)==t['accepts_without_receipt_at_prefix_cut'] and no_key==t['receipt_without_observed_accept']
    assert sum(x['zero_retire'] for x in segment)==t['zero_retire_trace_samples']
    assert all(k< LATENCY_MAX_TICKS for _,k in latency)
    saved=P/'derived'; a=saved/f'sq{q}_marker_intervals.csv'; b=saved/f'sq{q}_stream_check.json'
    with a.open('w',newline='') as f:
        csvout=csv.DictWriter(f,fieldnames=list(segment[0]));csvout.writeheader();csvout.writerows(segment)
    fullcycles=r['roi_cycles']; n=kinds['Q']; keep=thin
    data=dict(q=q,status='offline cross-check passed',trace_prefix_records=total,trace_prefix_cycles=n,marker_intervals=len(segment),
              max_pending_observed=max_pending,latency_distinct_bins=len(latency),thinned_record_kinds=sorted(THIN),
              thinned_prefix_records=keep,full_roi_cycles=fullcycles,
              full_roi_unthinned_linear_projection=round(total*fullcycles/n),
              full_roi_thinned_linear_projection=round(keep*fullcycles/n),
              projection_limit='extrapolation from q23 prefix only; not a bound for q23 remainder or q24/25',
              bounded_online_revision='Count Q occupancy/ROB state and C/R retirement in arrays each cycle and in per-marker windows; retain a separate bounded request/marker trace and aggregate accepts/receipts throughout ROI. Use explicit missing/truncated quality flags; save timing before trace/file validation and execute guest output outside ROI.')
    b.write_text(json.dumps(data,indent=2)+'\n')

if __name__=='__main__': main()
