"""Offline readback of valid intervals and explicitly censored trace prefixes; does not launch gem5."""
import configparser
import csv
import gzip
import hashlib
import json
import re
import struct
from collections import Counter,defaultdict
from pathlib import Path
from statistics import median

P=Path(__file__).resolve().parents[1]
O=P/'derived'
L=json.loads((P/'ROUND_LOCK.json').read_text())
I=json.loads((P/'raw/guest/identity.json').read_text())

def load(p): return json.loads(p.read_text())
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def put(p,val): p.write_text(json.dumps(val,indent=2,allow_nan=False)+'\n')
def csvout(p,rows):
    with p.open('w',newline='') as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]));out.writeheader();out.writerows(rows)
def hist(a): return dict(sorted(Counter(a).items()))


def roi(q):
    d=P/'raw'/f'sq{q}'
    if not d.is_dir(): return dict(q=q,status='not started (frozen stop-on-failure)',roi_cycles=None)
    first,last=load(d/'attempt.json'),load(d/'receipt.json')
    assert first['lock_sha256']==sha(P/'ROUND_LOCK.json') and first['argv']==L['argv'][str(q)]
    assert all(x['state'].startswith('T') for x in first['parked_151']+last['parked_151'])
    log=(d/'gem5.log').read_text(); stats=(d/'stats.txt').read_text()
    blocks=re.findall(r'^-+ Begin Simulation Statistics +-+\n(.*?)^-+ End Simulation Statistics +-+',stats,re.M|re.S)
    assert blocks
    stat={}
    for line in blocks[0].splitlines():
        entry,_,desc=line.partition('#'); fields=entry.split()
        if fields: stat[fields[0]]=(fields[1],desc.strip())
    val=lambda k: int(stat[k][0]); lo=val('finalTick')-val('simTicks'); hi=val('finalTick')
    tick=500; cycles,remainder=divmod(hi-lo,tick)
    assert not remainder and val('system.cpu.numCycles')==cycles and lo>0
    entering=[int(x) for x in re.findall(r'Entering event queue @ (\d+)',log)]
    assert entering[:2]==[0,lo]
    m=d/'measurement.json'
    capped=not m.is_file()
    if capped:
        # Script line of post-workend, post-trace-disposal guard. No subsequent simulate call;
        # gem5's atexit statistics dump is consequently still exactly at workend.
        source=(P/'tools/roi.py').read_text().splitlines()
        n=source.index('    assert 0<records<=lock[\'max_trace_records_per_q\'] and hi>lo and (hi-lo)%period == 0')+1
        assert re.search(r'roi\.py\('+str(n)+r'\): main',log) and len(blocks)==1 and entering==[0,lo]
        assert last['returncode']==1 and not last['timeout'] and (d/'output.bin').stat().st_size==0
    else:
        m=load(m)
        assert (m['begin_tick'],m['end_tick'],m['cycles'])==(lo,hi,cycles) and m['native_parity']
    assert f'gem5 executing on ' in log and f'pid {last["pid"]}' in log and first['argv'][1:3]==['-c','27']
    S=list(stat)
    keep=['simTicks','finalTick','simInsts','simOps','system.cpu.numCycles']+[k for k in S if re.fullmatch(
      r'system.cpu.(commit.(?:commitNonSpecStalls|commitSquashedInsts|commitEligibleSamples|numCommittedDist::(?:[0-5]|total))|'
      r'rename.(?:blockCycles|unblockCycles|serializeStallCycles|(?:ROB|IQ|LQ|SQ)FullEvents)|'
      r'iew.(?:blockCycles|unblockCycles|iqFullEvents|lsqFullEvents)|lsq0.(?:blockedByCache|squashedStores))',k)]
    csvout(O/f'sq{q}_roi_stats.csv',[dict(name=k,value=val(k),gem5_description=stat[k][1]) for k in keep])
    raw=d/'roi_trace.bin.gz'
    with gzip.open(raw,'rb') as f: rows=list(struct.iter_unpack('<QQQQIHBB',f.read()))
    assert all(a[0]<=b[0] for a,b in zip(rows,rows[1:]))
    assert len(rows)==(L['max_trace_records_per_q'] if capped else m['trace_records'])
    assert rows[0][0]==lo and chr(rows[0][-1])=='B' and rows[-1][0]<=hi
    upto=max(x[0] for x in rows if x[-1]==ord('Q'))
    # Conservative complete-prefix boundary: Q runs after CPU tick, but if cap exhaustion
    # can censor later events at a Q tick, discard that tick plus any incomplete following tick.
    if capped: upto=min(upto,rows[-1][0]-tick)
    else: assert upto==hi
    pref=[r for r in rows if r[0]<=upto]
    Q=[r for r in pref if r[-1]==ord('Q')]
    assert [r[0] for r in Q]==list(range(lo+tick,upto+tick,tick))
    assert all(0<=r[5]<=q and r[6]<=r[5] for r in Q)
    count=Counter(chr(r[-1]) for r in pref)
    accept={}; matched=[]; accepted_seqs=Counter(); pending_at_cut=[]
    outside=[]; retired_by_tick=Counter(); committed_by_seq={}; marks=[]
    pc1,pcrow,pc2=(int(I[k],16) for k in ('pass1_pc','row_pc','pass2_pc'))
    markers=[('pass1',pc1)]+[(f'pass1_row{i+1}',pcrow) for i in range(24)]+[('pass2',pc2)]+[(f'pass2_row{i+1}',pcrow) for i in range(24)]
    for t,seq,addr,req,size,sq,aux,kind in pref:
        kind=chr(kind)
        if kind in 'HM':
            assert req and req not in accept and not aux
            accept[req]=t,seq,addr,size,kind
            accepted_seqs[seq]+=1
        elif kind=='A':
            if req:
                when,s,a,z,k=accept.pop(req); assert (s,a,z)==(seq,addr,size)
                assert t>=when
                matched.append((when,t,seq,addr,size,k,(t-when)/tick))
            else: outside.append(seq)
        elif kind in 'CR':
            assert not aux
            retired_by_tick[t]+=1
            if kind=='C':
                assert seq not in committed_by_seq
                committed_by_seq[seq]=t
                if addr in {pc1,pcrow,pc2}:
                    label,p=markers[len(marks)]; assert addr==p
                    marks.append(dict(label=label,tick=t,seq=seq,pc=hex(addr),cycle_from_begin=(t-lo)//tick))
    # Check unkeyed receipts are not combined receipts for captured split accepts.
    assert not (set(outside)&set(accepted_seqs))
    for req,(t,s,a,z,k) in sorted(accept.items()):
        pending_at_cut.append(dict(request_id=req,accept_tick=t,seq=s,physical_address=hex(a),bytes=z,class_=k))
    assert len(accepted_seqs)==count['H']+count['M'] and all(v==1 for v in accepted_seqs.values())
    assert count['H']+count['M']==len(matched)+len(accept) and count['A']==len(matched)+len(outside)
    assert all(0<=x<=5 for x in retired_by_tick.values())
    marker_rows=[]
    prev=lo
    for mark in marks:
        t=mark['tick']; marker_rows.append({**mark,'cycles_since_previous_marker':(t-prev)//tick,'kind':'retired call-store µop'}); prev=t
    marker_rows.append(dict(label='complete_trace_prefix_end' if capped else 'workend',tick=upto,seq=None,pc=None,
                            cycle_from_begin=(upto-lo)//tick,cycles_since_previous_marker=(upto-prev)//tick,kind='boundary, not call'))
    assert sum(x['cycles_since_previous_marker'] for x in marker_rows)==len(Q)
    csvout(O/f'sq{q}_markers.csv',marker_rows)
    csvout(O/f'sq{q}_sq_occupancy.csv',[dict(sq_entries=k,post_tick_samples=v) for k,v in hist(r[5] for r in Q).items()])
    packets=[dict(accept_tick=a,receipt_tick=b,store_seq=seq,physical_address=hex(addr),bytes=size,
                  l1d_cache_class=k,accept_to_receipt_cycles=c,
                  retire_to_accept_cycles=(a-committed_by_seq[seq])/tick if seq in committed_by_seq else None)
             for a,b,seq,addr,size,k,c in matched]
    # Raw compressed trace retains exact matched records; summary distributions avoid a second large trace.
    retire_delay=[p['retire_to_accept_cycles'] for p in packets if p['retire_to_accept_cycles'] is not None]
    assert not retire_delay or min(retire_delay)>=0
    times=[p['accept_to_receipt_cycles'] for p in packets]
    per_k={k:{'n':len(a),'min':min(a),'median':median(a),'max':max(a)} for k in ('H','M')
           if (a:=[p['accept_to_receipt_cycles'] for p in packets if p['l1d_cache_class']==k])}
    per_cycle={
      'post_tick_sq_occupancy_hist':hist(r[5] for r in Q),
      'post_tick_stores_to_wb_hist':hist(r[6] for r in Q),
      'post_tick_sq_full_samples':sum(r[5]==q for r in Q),
      'post_tick_lsq_cache_blocked_flag_samples':sum(bool(r[3]&2) for r in Q),
      'post_tick_rob_nonempty_head_unready_samples':sum(r[4]>0 and not (r[3]&5) for r in Q),
      'post_tick_rob_nonempty_load_head_unready_samples':sum(r[4]>0 and not (r[3]&5) and r[3]&8!=0 for r in Q),
      'zero_retire_trace_samples':sum(not retired_by_tick[r[0]] for r in Q),
      'zero_retire_and_post_tick_sq_full_samples':sum(not retired_by_tick[r[0]] and r[5]==q for r in Q),
      'zero_retire_and_post_tick_rob_head_unready_samples':sum(not retired_by_tick[r[0]] and r[4]>0 and not (r[3]&5) for r in Q),
    }
    return dict(q=q,status='partial (ROI timing valid; trace capped; gem5 output parity missing)' if capped else 'complete',
      begin_tick=lo,end_tick=hi,roi_cycles=cycles,measured_host_wall_s=last['wall_s'],process_returncode=last['returncode'],
      timing_source='marker-reset relative simTicks and absolute finalTick at workend atexit; numCycles cross-check' if capped else 'marker readbacks and reset/dump stats',
      verified_gem5_output=not capped,full_roi_stats={k:val(k) for k in keep},
      trace=dict(records_on_disk=len(rows),raw_bytes=len(rows)*L['trace_record_bytes'],compressed_bytes=raw.stat().st_size,
                 last_record_tick=rows[-1][0],cap_hit=capped,last_complete_prefix_sample_tick=upto,
                 complete_prefix_cycles=len(Q),complete_prefix_fraction=len(Q)/cycles,
                 event_count_by_kind=dict(sorted(count.items())),
                 accepts_to_l1d_hit=count['H'],accepts_to_l1d_miss=count['M'],cpu_data_access_complete=count['A'],
                 matched_accept_receipt=len(matched),receipt_without_observed_accept=len(outside),
                 accepts_without_receipt_at_prefix_cut=len(accept),accepts_pending_at_cut=pending_at_cut,
                 matched_latency_by_cache_class_cycles=per_k,
                 matched_total_receipt_latency_median_cycles=median(times) if times else None,
                 matched_retire_to_accept_delay_cycles={'n':len(retire_delay),'min':min(retire_delay),'median':median(retire_delay),'max':max(retire_delay)} if retire_delay else None,
                 number_of_row_call_markers=sum(x['pc']==hex(pcrow) for x in marks),number_of_pass_call_markers=sum(x['pc']!=hex(pcrow) for x in marks),
                 **per_cycle))


def main():
    R=P.parents[2]
    assert all(sha(R/p)==h for p,h in L['sha256'].items())
    results=[roi(q) for q in L['q_order']]
    vals={r['q']:r['roi_cycles'] for r in results}
    h23=P.parents[1]/'20261129-wm-chiplet-cpu-fusion-row-state/raw/P4/factorial/n24/sq23'
    c23=P/'raw/sq23/config.ini'
    previous_check=None
    if c23.exists():
        def ini(p):
            parser=configparser.ConfigParser(interpolation=None); parser.optionxform=str
            parser.read(p); return parser
        a,b=ini(h23/'config.ini'),ini(c23)
        assert a.sections()==b.sections()
        changes=[(s,k) for s in a.sections() for k in sorted(set(a[s])|set(b[s])) if a[s].get(k)!=b[s].get(k)]
        assert changes==[('system.cpu.workload','cwd'),('system.cpu.workload','executable'),('system.cpu.workload','output')]
        assert b['system.cpu']['SQEntries']=='23' and b['system.clk_domain']['clock']=='500'
        prior,=load(h23/'reference.json')['rows']
        assert prior['id']=='s0_e21'
        previous_check=dict(historical_case=prior['id'],historical_begin_tick=prior['begin'],historical_end_tick=prior['end'],
                            historical_cycles=prior['cycles'],new_minus_historical_cycles=vals[23]-prior['cycles'],
                            config_fields_changed=changes,historical_config_sha256=sha(h23/'config.ini'),
                            new_config_sha256=sha(c23),historical_reference_sha256=sha(h23/'reference.json'))
    interpolation=None
    if all(vals.values()):
        linear=(vals[23]+vals[25])/2
        w=(1/24-1/25)/(1/23-1/25)
        inverse=w*vals[23]+(1-w)*vals[25]
        interpolation=dict(linear_cycles=linear,inverse_q_cycles=inverse,q24_error_linear=linear-vals[24],q24_error_inverse_q=inverse-vals[24])
    put(O/'summary.json',dict(case=I['case'],seed=I['seed'],source='newly captured and distinct Walker 149 real input',
        lock_sha256=sha(P/'ROUND_LOCK.json'),native_output_sha256=I['native_sha256'],native_to_gpu_max_abs_error=I['cpu_gpu_max_abs_error'],
        q_results=results, historical_q23_config_check=previous_check,
        interpolation=interpolation, capacity_ranking_available=interpolation is not None))
    csvout(O/'timing.csv',[{k:r.get(k) for k in ('q','status','begin_tick','end_tick','roi_cycles','measured_host_wall_s','verified_gem5_output')} for r in results])

if __name__=='__main__': main()
