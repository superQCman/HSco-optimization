"""Verify actual guest snapshots/dispatch, numeric errors and disjoint clocks against sealed source."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import struct

F=Path(__file__).resolve().parent
SRC=F/'raw/source'
SCOPE={1:('cpu','0–4 + dispatch 5'),2:('visibility','5 captured NPU return'),3:('cpu','6–8 + dispatch 9'),
       4:('visibility','9 captured NPU return'),5:('cpu','10–19 + dispatch 20; 14 capture-only'),
       6:('visibility','20 captured NPU return'),7:('cpu','21–23 + dispatch 24'),
       8:('visibility','24 captured NPU return'),9:('cpu','25–27 + dispatch 28'),
       10:('visibility','28 captured NPU return'),11:('cpu','29–34 pre-RNG')}
RET={5:(2,0),9:(7,0),20:(18,0),24:(22,0),28:(26,0)}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def stage_payload(t):
    data=(SRC/(t['sha256']+'.bin')).read_bytes()
    assert sha(data)==t['sha256'] and len(data)==t['bytes'] and t['dtype']=='torch.float32'
    return data


def numeric(actual, expected, lock):
    ns=len(actual)//4
    assert len(actual)==len(expected)==4*ns
    atol=lock['checks']['CPU_vs_source_and_NPU_request_activation']['atol']
    rtol=lock['checks']['CPU_vs_source_and_NPU_request_activation']['rtol']
    worst=score=0.0
    for (a,),(b,) in zip(struct.iter_unpack('<f',actual),struct.iter_unpack('<f',expected)):
        assert math.isfinite(a) and math.isfinite(b)
        worst=max(worst,abs(a-b)); score=max(score,abs(a-b)/(atol+rtol*abs(b)))
    return {'bytes':len(actual),'sha256':sha(actual),'source_sha256':sha(expected),'bitwise_equal':actual==expected,
            'max_abs_diff':worst,'max_tolerance_fraction':score}


def check_snapshot(data, source, lock):
    seed, branch, monitor_reset, arena_words=struct.unpack_from('<4I',data)
    assert seed==lock['seed'] and branch==monitor_reset==1 and 0<arena_words<=100000
    rows=source['pitch']; tensors=source['tensors']; reqs=[]; offset=16; snapshots={}; activated={}
    oracle={(row['event_id'],i):v for row in rows[:35] for i,v in enumerate(
            [row['output']] if row['event_id']==0 else row.get('outputs',[]))}
    for k in RET:
        ids=struct.unpack_from('<7I',data,offset); offset+=28
        bias,x,w=rows[k]['inputs']; y=rows[k]['outputs'][0]
        assert ids==(bias['object'],x['object'],w['object'],y['object'],*y['shape'],x['shape'][1])
        reqs.append({'event':k,'bias_object':ids[0],'activation_object':ids[1],'weight_object':ids[2],
                     'return_object':ids[3],'M':ids[4],'N':ids[5],'K':ids[6]})
    while offset<len(data):
        i,j,obj,rank,d0,d1,d2,s0,s1,s2,off,n=struct.unpack_from('<12I',data,offset); offset+=48
        v=oracle.pop((i,j))
        assert (obj,rank,[d0,d1,d2][:rank],[s0,s1,s2][:rank],off)==(v['object'],len(v['shape']),v['shape'],v['stride'],v['storage_offset_elements']), (i,j)
        actual=data[offset:offset+4*n]; offset+=4*n
        key=f'{i}.{j}'
        if i in (4,8,17,19,23,27):
            assert not n
            snapshots[key]={'descriptor_matches':True,'payload':'transpose alias of sealed checkpoint' if i!=17 else 'undefined allocation'}
            continue
        assert n==math.prod(v['shape'])
        t = (tensors['1']['inputs'][0] if i==0 else tensors[str(i)]['outputs'][j])
        expected = stage_payload(t)
        result=numeric(actual,expected,lock)
        assert result['max_tolerance_fraction']<=1, (i,j,result)
        if i in (0,1,2,*RET): assert result['bitwise_equal'], (i,j,result)
        snapshots[key]={'descriptor_matches':True,**result}
        activated[i,j]=actual
    assert not oracle and offset==len(data)
    for req in reqs:
        e=req['event']
        metric=numeric(activated[RET[e]],stage_payload(tensors[str(e)]['inputs'][1]),lock)
        assert metric['max_tolerance_fraction']<=1, (e,metric)
        req['activation_from_actual_CPU_output']=list(RET[e]); req['activation_vs_captured_request']=metric
        req['return_payload']=snapshots[f'{e}.0']
    return {'sha256':sha(data),'bytes':len(data),'reset_branch':'episode_reset','monitor_prior_latent':'absent',
            'scratch_arena_high_water_bytes':arena_words*4,'snapshots':snapshots,'npu_requests':reqs}


def clock_partition(times, period):
    a,b=times[0]
    assert b>a and all(t%period==0 for pair in times.values() for t in pair)
    ticks=lambda start,end: (end-start)//period
    cpu=vis=0
    intervals=[]; gaps=[]; prev=a
    for i,(category,scope) in SCOPE.items():
        start,end=times[i]
        assert prev<=start<end<=b
        gaps.append(ticks(prev,start)); prev=end
        duration=ticks(start,end)
        cpu+=duration if category=='cpu' else 0
        vis+=duration if category=='visibility' else 0
        intervals.append({'marker_id':i,'category':category,'source_scope':scope,'start':start,'end':end,'duration':duration})
    gaps.append(ticks(prev,b))
    window=ticks(a,b)
    assert window==cpu+vis+sum(gaps)
    lo,hi=times[12]
    assert b<=lo<hi
    return {'start':a,'end':b,'window':window,'CPU_groups':cpu,'NPU_payload_visibility_groups':vis,
            'unassigned_inter_marker_edges':sum(gaps),'individual_edge_gaps':gaps,'marker_only_control':ticks(lo,hi),
            'control_after_outer_window':True,'intervals':intervals,'reconciled':True}


def main():
    p=argparse.ArgumentParser();p.add_argument('phase',choices=('native','paired')); args=p.parse_args()
    source=read(SRC/'capture.json'); lock=read(F/'PILOT_LOCK.json')
    assert source['comparison']['pass'] and source['comparison']['bitwise_rollout_match'],source['comparison']
    native=(F/'raw/native.bin').read_bytes()
    report=check_snapshot(native,source,lock)
    stamps=(F/'raw/native.tsc').read_bytes()
    assert len(stamps)==13*16
    report['native_invariant_tsc_ticks_not_core_cycles']=clock_partition(dict(enumerate(struct.iter_unpack('<QQ',stamps))),1)
    elf_sha=sha((F/'build/pilot').read_bytes()); report['ELF_sha256']=elf_sha
    if args.phase=='paired':
        gemout=(F/'raw/sq32/stdout.bin').read_bytes()
        assert gemout==native
        sim=read(F/'raw/sq32/clock.json'); assert sim['sq']==32 and sim['clock_hz']==2_000_000_000
        pairs=defaultdict(lambda:[None,None])
        for m in sim['markers']:
            idx=int(m['kind']=='workend'); assert pairs[m['id']][idx] is None
            pairs[m['id']][idx]=m['tick']
        assert set(pairs)==set(range(13))
        part=clock_partition(pairs,sim['period_ticks'])
        report.update({'gem5_snapshot_sha256':sha(gemout),'bitwise_same_run_snapshots_native_vs_gem5':True,
                       'gem5_CPU_cycles':part,'gem5_tick_period_ps':sim['period_ticks'],
                       'gem5_start_and_stop_ps':[sim['startup_tick'],sim['exit_tick']],
                       'gem5_simulation_host_s':sim['simulation_host_ns']/1e9})
    with (F/f'{args.phase}_checks.json').open('x') as f:
        json.dump(report,f,indent=2,allow_nan=False);f.write('\n')
    print(args.phase, 'verified',len(report['snapshots']),'snapshots,',len(report['npu_requests']),'requests',report['sha256'])
    if args.phase=='paired':
        print('SQ32 cycles', {k:v for k,v in part.items() if k not in ('intervals','individual_edge_gaps')})


if __name__=='__main__':
    main()
