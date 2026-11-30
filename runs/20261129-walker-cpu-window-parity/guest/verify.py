"""Check actual guest output packets, comparisons, clocks and feasible scope."""
import collections
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import zipfile

F=Path(__file__).resolve().parent; B=F/'build'; N=F/'native'; S=F/'sq32'
OLD=F.parents[1]/'20261129-walker-cpu-window-admission/functional/raw/source'
H=struct.Struct('<11I'); MAGIC=0x574b3139


def load(path):return json.loads(path.read_bytes())


def sha(b):return hashlib.sha256(b).hexdigest()


def packets(b,strict=True):
    i=0
    while i+H.size<=len(b):
        h=H.unpack_from(b,i);magic,k,e,o,c,m,n,a,nbytes,pre,post=h
        assert magic==MAGIC and 1<=k<=8 and nbytes<1<<24,(i,h)
        if i+H.size+nbytes>len(b):break
        yield (k,e),h,b[i+H.size:i+H.size+nbytes]
        i+=H.size+nbytes
    assert not strict or i==len(b),(i,len(b))


def metric(data,ref,n,atol,rtol):
    assert len(data)%4==0 and len(ref)==n*4
    a=list(struct.iter_unpack('<f',data)); count=len(a)
    pos=range(n) if count==n else ((i*(n-1))//(count-1) if count>1 else 0 for i in range(count))
    paired=[(x,struct.unpack_from('<f',ref,o*4)[0]) for (x,),o in zip(a,pos)]
    assert len(paired)==count and all(math.isfinite(x) and math.isfinite(y) for x,y in paired)
    absolute=max(abs(x-y) for x,y in paired)
    score=max(abs(x-y)/(atol+rtol*abs(y)) for x,y in paired)
    return {'elements_compared':count,'max_abs':absolute,'max_tolerance_fraction':score,
            'pass':score<=1,'bitwise_equal':all(struct.pack('<f',x)==struct.pack('<f',y) for x,y in paired)}


def e65_independent(oracle_rng):
    src=load(OLD/'capture.json')['tensors']
    def old(e,which,i):
        h=src[str(e)][which][i]['sha256'];q=(OLD/(h+'.bin')).read_bytes();assert sha(q)==h;return q
    latent=old(18,'outputs',0)
    mean_and_std=struct.unpack('<288f',old(28,'outputs',0))
    noise=struct.unpack('<144f',oracle_rng)
    lo=struct.unpack('<q',old(34,'inputs',0))[0]
    diff=struct.unpack('<q',old(30,'inputs',0))[0]
    def f32(x):return struct.unpack('<f',struct.pack('<f',x))[0]
    dest=bytearray()
    for r in range(24):
        dest.extend(latent[r*512*4:(r+1)*512*4])
        for j in range(6):
            mu=mean_and_std[r*12+j];std=mean_and_std[r*12+j+6]
            logstd=f32(lo+f32((diff*0.5)*f32(f32(math.tanh(std))+1.)))
            action=f32(math.tanh(f32(mu+f32(noise[r*6+j]*f32(math.exp(logstd))))))
            dest.extend(struct.pack('<f',action))
    return bytes(dest)


def native():
    b=(N/'replay.bin').read_bytes(); out={key:(head,data) for key,head,data in packets(b)}
    m=load(B/'manifest.json'); br=load(N/'broker.json')['responses']
    for key,h,d in packets((N/'host.bin').read_bytes()):
        k,e=key
        if k!=8:assert out[key]==(h,d),key
        else:assert sha(d)==br[str(e)]['request_full_sha256'],e
    assert out[(7,m['declared_last_event'])][0][-1]==16
    rng={x['event']:x for x in m['rng_reference_transitions']}
    checks={}
    with zipfile.ZipFile(B/'expected.zip') as oracle:
        for key in m['verification_keys']:
            k,e=map(int,key.split(':'));h,data=out[k,e];ref=oracle.read(key+'.bin');n=h[4]
            if k in (4,5) or (k==6 and h[7]==1):
                assert data==ref,(k,e);checks[key]={'bitwise_equal':True,'elements_compared':n,'pass':True}
            else:
                atol,rtol=(2e-6,2e-6) if e in rng else (2e-5,1e-4)
                checks[key]=metric(data,ref,n,atol,rtol)
                assert checks[key]['pass'] and (k!=3 or checks[key]['bitwise_equal']),(key,checks[key])
            if e in rng:assert h[-2:]==(rng[e]['before'],rng[e]['after']), (key,h,rng[e])
        ref=e65_independent(oracle.read('2:35.bin'))
        h,d=out[(1,65)]; score=metric(d,ref,h[4],2e-5,1e-4)
        assert len(d)==49728 and score['pass'],score
        assert sha(d)==br['65']['request_full_sha256']
        # Partition actual request. Every one of the 144 sampled action components is checked.
        action=b''.join(d[(r*518+512)*4:(r+1)*518*4] for r in range(24))
        actref=b''.join(ref[(r*518+512)*4:(r+1)*518*4] for r in range(24))
        actioncheck=metric(action,actref,144,2e-5,1e-4);assert actioncheck['pass']
    result={'native_completion':m['declared_last_event'],'request_descriptors':sum(k==1 for k,e in out),
            'archived_source_returns_checked':m['source_mailbox_events'],'substitute_returns_count':len(br),
            'native_binary_sha256':sha(b),'compared_checks':checks,
            'e65_full_activation_reference_reconstructed_independently_from_archived_oracle_not_supplied_to_guest':score,
            'e65_action_columns':actioncheck,'e65_SHA256':sha(d)}
    (N/'verify.json').open('x').write(json.dumps(result,indent=2)+'\n')
    print('Native verified through',m['declared_last_event'],':',len(checks),'operator/fixture checks;',len(br),'substitute responses;',score)


def clocks(records):
    pairs=collections.defaultdict(dict)
    for r in records:
        if r['kind'] in ('workbegin','workend'):
            assert r['kind'] not in pairs[r['id']] and r['tick']%500==0
            pairs[r['id']][r['kind']]=r
    def part(i):
        a,b=pairs[i]['workbegin'],pairs[i]['workend'];assert b['tick']>=a['tick']
        return {'cycles':(b['tick']-a['tick'])//500,'simulator_host_s':b['scope_s']-a['scope_s'],
                'start_tick':a['tick'],'end_tick':b['tick']}
    done={i:part(i) for i,v in pairs.items() if len(v)==2}
    cpu=sum(v['cycles'] for i,v in done.items() if 1000<=i<2000)
    mailbox=sum(v['cycles'] for i,v in done.items() if 2000<=i<3000)
    edges=None
    if 0 in done:
        lo=done[0]['start_tick'];hi=done[0]['end_tick'];edges=0;prev=lo
        in_window=[v for i,v in done.items() if 1000<=i<3000];assert all(lo<=v['start_tick']<=v['end_tick']<=hi for v in in_window)
        for v in sorted(in_window,key=lambda x:x['start_tick']):
            assert v['start_tick']>=prev;edges+=(v['start_tick']-prev)//500;prev=v['end_tick']
        edges+=(hi-prev)//500;assert done[0]['cycles']==cpu+mailbox+edges
    return {'outer':done.get(0),'completed_cpu_groups_cycles':cpu,'completed_mailbox_visibility_groups_cycles':mailbox,
            'unassigned_marker_and_sample_export_gap_cycles':edges,'groups':done}


def paired():
    source=load(N/'verify.json'); manifest=load(B/'manifest.json'); lock=load(F/'DEV_LOCK.json')
    n=(N/'replay.bin').read_bytes();s=(S/'stdout.bin').read_bytes(); assert n.startswith(s)
    is_done=(S/'exit.json').exists()
    if is_done:assert n==s
    data={k:(h,d) for k,h,d in packets(s,strict=is_done)}
    parsed=[json.loads(l) for l in (S/'clock.jsonl').read_text().splitlines()]
    assert [(v['kind'],v['id']) for v in parsed if v['kind'] in ('workbegin','workend')]==[tuple(r) for r in lock['marks'][:sum(v['kind'] in ('workbegin','workend') for v in parsed)]]
    clock=clocks(parsed)
    native_mark=[(i,v,t) for i,v,t in struct.iter_unpack('<3Q',(N/'replay.tsc').read_bytes())]
    assert [('workend' if v else 'workbegin',i) for i,v,t in native_mark]==[tuple(r) for r in lock['marks']]
    native_tsc_outer=[t for i,v,t in native_mark if i==0]; assert len(native_tsc_outer)==2
    e65=(1,65) in data
    results={'kind':'SQ32 simulated CPU timings for compiled recorded-shape continuous prefix; not full Walker planner/controller, not real external service latency',
             'sim_exit_pass':is_done,'functional_native_exact_emitted_byte_prefix':True,'output_bytes':len(s),
             'gem5_raw_output_sha256':sha(s),'last_completed_mailbox_event':max((e for k,e in data if k==3),default=None),
             'complete_through_e221':(7,221) in data,'archived_source_anchored_requests':[e for k,e in data if k==1 and e<65],
             'verified_e65_full_activation':source['e65_full_activation_reference_reconstructed_independently_from_archived_oracle_not_supplied_to_guest'] if e65 else None,
             'verified_e65_action_columns':source['e65_action_columns'] if e65 else None,'e65_SHA256':source['e65_SHA256'] if e65 else None,
             'module_topk_exact_events':[e for k,e in data if k==5],
             'module_stochastic_verified_events':[e for k,e in data if k==6],
             'integrated_stochastic_verified_events':[e for k,e in data if k==2 and str(k)+':'+str(e) in source['compared_checks'] and e in (35,94,153,187)],
             'clock':clock,'native_outer_invariant_tsc_ticks_not_core_cycles':native_tsc_outer[1]-native_tsc_outer[0]}
    full=manifest['shapes_and_size']['two_step']; measured=clock['groups'].get(1202)
    size={'two_step_uncompressed_raw_return_bytes':full['return_bytes_uncompressed'],
          'ELF_file_cap_bytes':lock['ELF_file_cap_bytes'],'separate_mailbox_file_cap_bytes':lock['mailbox_file_cap_bytes'],
          'compiled_ELF_bytes':(B/'walker119').stat().st_size,'compiled_mailbox_bytes':(N/'mailbox.bin').stat().st_size,
          'full_mish_elements':full['mish_elements'],'full_mish_calls_by_shape':full['mish_calls_by_shape'],
          'limits':'Raw return size assumes uncompressed captured/replayed FP32 mailboxes. Not a universal ELF size lower bound; streaming shifts bytes, compression and coupled service unqualified.'}
    if measured:
        rate=measured['simulator_host_s']/262144
        size.update({'measured_512x512_mish':measured,'measured_mish_s_per_element':rate,
                     'all_same_shape_mish_only_scaled_host_s':rate*262144*full['mish_calls_by_shape']['512x512'],
                     'all_mish_only_scaled_host_s':rate*full['mish_elements'],
                     'projection_limit':'Shape-aware same implementation projection; non-Mish work excluded; not actual full-window time or a bound for optimized backends.'})
    results['feasibility']=size
    (F/'RESULTS.json').open('x').write(json.dumps(results,indent=2)+'\n')
    print('SQ32:',{k:v for k,v in results.items() if k not in ('clock','feasibility')}); print('Clock:',{k:v for k,v in clock.items() if k!='groups'});print('Feasibility:',size)


if __name__=='__main__':{'native':native,'paired':paired}[sys.argv[1]]()
