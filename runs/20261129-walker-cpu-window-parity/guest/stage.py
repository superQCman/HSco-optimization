"""Compile sealed Walker shapes/aliases and admissible inputs, never target CPU samples."""
import ast
import collections
import hashlib
import io
import json
import math
from pathlib import Path
import pickle
import struct
import zipfile

F=Path(__file__).resolve().parent
R=F.parents[2]
SHARED=R/'runs/20261129-wm-chiplet-shared-path-validation'
RAW=SHARED/'raw/P2/walker_119'
OLD=F.parent.parent/'20261129-walker-cpu-window-admission/functional/raw/source'
WINDOW=F.parent/'window/source'
BUILD=F/'build'
N=0xffffffff
STOP=221
OLD_RET={5,9,20,24,28}
SNAP={6,7,12,35,46,58,76,94,105,135,153,164,176,187,198,201,202,217,219}
BUDGET=32<<20
OP=dict(_to_copy='COPY',copy_='COPY',repeat='REPEAT',cat='CAT',addmm='GEMM',native_layer_norm='LN',
        _softmax='SOFTMAX',sum='SUM',randn_like='NORM',randn='NORM',empty='ALLOC',zeros='FILL',full='FILL',
        add='ADD',sub='SUB',mul='MUL',div='DIV',rsub='RSUB',mish='MISH',tanh='TANH',pow='POW',
        relu='RELU',exp='EXP',log='LOG',neg='NEG',clamp='CLAMP',linspace='LINSPACE',sign='SIGN',abs='ABS')
OP.update({k:'VIEW' for k in 'split t view select slice lift_fresh unsqueeze'.split()})
OP.update(observation_ready='OBS',begin_task='BEGIN',retire_storage='RETIRE',branch_visible='BRANCH')


def rows(path=RAW/'aten_calls.jsonl'):
    with path.open() as f:
        for line in f:
            yield json.loads(line)


def sha(b):return hashlib.sha256(b).hexdigest()


def load_json(path):return json.loads(path.read_bytes())


def spec_payload(spec):
    b=(OLD/(spec['sha256']+'.bin')).read_bytes()
    assert len(b)==spec['bytes'] and sha(b)==spec['sha256']
    return b


def npy(archive,name):
    raw=archive.read(name+'.npy')
    assert raw[:8]==b'\x93NUMPY\x01\x00'
    n=struct.unpack_from('<H',raw,8)[0]
    h=ast.literal_eval(raw[10:10+n].decode('ascii').strip())
    assert not h['fortran_order'] and h['descr'] in ('<f4','<i8')
    data=raw[10+n:]; assert len(data)==math.prod(h['shape'])*int(h['descr'][-1])
    return data


class TensorManifest(pickle.Unpickler):
    def find_class(self,m,n):
        if (m,n)==('collections','OrderedDict'):return collections.OrderedDict
        if m=='torch' and n in ('FloatStorage','LongStorage','DoubleStorage'):return n
        if m=='torch._utils' and n=='_rebuild_tensor_v2':return lambda s,o,shape,stride,*_: (s,o,shape,stride)
        raise pickle.UnpicklingError((m,n))

    def persistent_load(self,token):
        assert len(token)==5 and token[0]=='storage' and token[3]=='cpu'
        return token


def checkpoint():
    cfg=load_json(SHARED/'configs/TD_SCENARIO.json')
    path=R/'wm_h100_phase0'/cfg['checkpoint']
    assert sha(path.read_bytes())==cfg['checkpoint_sha256']
    z=zipfile.ZipFile(path); base=z.namelist()[0].split('/')[0]
    d=TensorManifest(io.BytesIO(z.read(base+'/data.pkl'))).load()['model']
    return z,base,d,cfg['checkpoint_sha256']


def main():
    BUILD.mkdir(exist_ok=True)
    root=load_json(OLD/'capture.json'); assert root['comparison']['bitwise_rollout_match']
    saved=root['tensors']; two=[r for r in rows() if r['logical_step']<2]; assert len(two)==3730
    prefix=two[:STOP+1]; assert [r['event_id'] for r in prefix]==list(range(STOP+1))
    assert [r['event_id'] for r in two if r['name']=='action_ready']==[1857,3729]
    objects={r['object_id']:r for r in load_json(RAW/'objects.json')}
    state={}; blobs={}; refs={}; expect={}; kinds={}; step_code=[]; transient={}; used=0; source_rets={}

    def blob(name,data,role,**extra):
        path=BUILD/(name+'.bin');path.write_bytes(data)
        blobs[name]={'path':str(path.relative_to(F)),'bytes':len(data),'sha256':sha(data),'role':role,**extra}
        return name

    def init(obj,data,role,**extras):
        state[obj]=blob('init_'+str(obj),data,role,**extras)
        return state[obj]

    z,base,d,model_sha=checkpoint()
    init(63,spec_payload(saved['1']['inputs'][0]),'external_observation')
    source_rets={e:blob('ret_'+str(e),spec_payload(saved[str(e)]['outputs'][0]),'archived_NPU_mailbox',source_event=e)
                 for e in sorted(OLD_RET)}
    for r in prefix:
        e=r['event_id']; name=r['name']; op=OP[name.split('.')[1] if name.startswith('aten.') else name]
        ins,outs=r.get('inputs',[]),r.get('outputs',[])
        if op=='OBS':outs=[r['output']]
        for item in ins:
            o=item['object']
            if o in state or o in transient:continue
            if op=='VIEW' and 'lift_fresh' in name:
                # TensorDict `action_prob: 1.` runtime literal in WorldModel.pi.
                assert o in (117,174,231) and not item['shape']
                init(o,struct.pack('<f',1.),'runtime_literal',source_event=e)
                continue
            rec=objects[o]; assert rec['origin']=='checkpoint' and o<63
            label=rec['label']; p=d.get(label)
            if o in (50,51):
                loc=(34 if o==50 else 30)
                raw=spec_payload(saved[str(loc)]['inputs'][0]); assert item['dtype']=='int64'
                data=struct.pack('<f',struct.unpack('<q',raw)[0]); role='checkpoint_scalar_explicit_F32_conversion'
            else:
                (token,off,shape,stride)=p; assert not off and token[1]=='FloatStorage'
                data=z.read(base+'/data/'+token[2]); assert len(data)==rec['storage_bytes']==token[4]*4
                assert tuple(item['shape'])==shape and tuple(item['stride'])==stride
                role='checkpoint_storage'
            init(o,data,role,label=label,checkpoint_sha256=model_sha)
        for out in outs:
            o=out['object']
            if o not in state and o not in transient:
                assert op not in ('OBS','VIEW') and out['storage_offset_elements']==0
                assert out['dtype']=='float32' and len(out['shape'])<=3
                count=math.prod(out['shape']); transient[o]=count;used=((used+15)&~15)+count
        sc=r.get('scalars',{}); s=t=0.
        if op in ('ADD','SUB','MUL','DIV','RSUB'):s=sc.get('other',0.)
        if op=='LN':s=sc['eps'];assert len(sc['normalized_shape'])==1
        if op in ('SUM','SOFTMAX'):assert sc['dim']==([-1] if op=='SUM' else -1)
        if op=='POW':assert sc['exponent']==2
        if op=='CAT':assert sc['dim']==-1 and len(ins)==2
        if op=='FILL':s=sc.get('fill_value',0.)
        if op=='CLAMP':s,t=sc['min'],sc['max']
        if op=='LINSPACE':s,t=sc['start'],sc['end']
        allv=[*ins,*([None]*(3-len(ins))),*outs,*([None]*(3-len(outs)))];assert len(allv)==6
        def csv(a):return ','.join(map(str,a))
        def v(item):
            if item is None:return '{NONE,0,{0},{0},0}'
            dims=item['shape']; assert len(dims)<=3
            return '{'+f"{item['object']},{len(dims)},{{{csv(dims) or '0'}}},{{{csv(item['stride']) or '0'}}},{item['storage_offset_elements']}"+'}'
        row=[str(e),op,*map(v,allv),float(s).hex()+'f',float(t).hex()+'f',source_rets.get(e,'nullptr'),str(e in SNAP).lower()]
        step_code.append('{'+','.join(row)+'},')
        for j,item in enumerate(ins):
            if op=='GEMM' and e in OLD_RET and j==1:
                spec=saved[str(e)]['inputs'][1]; expect[f'1:{e}']=spec_payload(spec)
        if e in OLD_RET:expect[f'3:{e}']=spec_payload(saved[str(e)]['outputs'][0])
        if e in SNAP and str(e) in saved:expect[f'2:{e}']=spec_payload(saved[str(e)]['outputs'][0])
    assert prefix[-1]['name']=='aten.addmm.default' and len(state)==46

    q=[]; selection=zipfile.ZipFile(WINDOW/'selection_and_rng.npz'); qual=[]
    for x in rows(WINDOW/'calls.jsonl'):
        e=x['capture_event']; key=f"{x['step']}_{x['ordinal']}"
        if x['name']=='aten.topk.default':
            data=npy(selection,key+'_scores'); assert len(data)==512*4
            q.append((e,0,512,0,blob(f'score_{e}',data,'independent_module_topk_input',source_event=e),True,True))
            expect[f'4:{e}']=npy(selection,key+'_values');expect[f'5:{e}']=npy(selection,key+'_indices')
        elif x['name'] in ('aten.exponential_.default','aten.randperm.default'):
            kind=1 if 'randperm' in x['name'] else 2
            a,b=x['rng_offsets'];n=5 if kind==1 else 64
            q.append((e,kind,n,a,'nullptr',False,False));expect[f'6:{e}']=npy(selection,key+'_sample')
            qual.append({'event':e,'kind':kind,'before':a,'after':b,'n':n})
        elif x['name'] in ('aten.randn_like.default','aten.randn.default') and e<=STOP:
            expect[f'2:{e}']=npy(selection,key+'_sample');a,b=x['rng_offsets']
            qual.append({'event':e,'kind':3,'before':a,'after':b,'n':math.prod(x['outputs'][0][1])})
    assert len(q)==26 and len(qual)==18
    assert len([r for r in prefix if r['name']=='aten.addmm.default'])==21
    # These expectations are not assembled into the ELF.
    with zipfile.ZipFile(BUILD/'expected.zip','w',compression=zipfile.ZIP_DEFLATED) as out:
        for key,data in sorted(expect.items()):out.writestr(key+'.bin',data)
    asm=['.section .rodata']; dec=[]
    for name,b in blobs.items():
        asm+=['.balign 64',f'.global {name}',f'.type {name},@object',f'{name}:',f'  .incbin "{F/b["path"]}"',f'.size {name},.-{name}']
        dec+=[f'extern "C" const float {name}[];']
    (BUILD/'payload.S').write_text('\n'.join(asm+['.section .note.GNU-stack,"",@progbits','']))
    constants=[f'constexpr unsigned NONE={N}u, OBJECTS={1+max(*transient,*state)}, ARENA_WORDS={used}, LAST_EVENT={STOP};']
    initial=['static const Init initial[]={',*[f'{{{o},{n},{blobs[n]["bytes"]//4}}},' for o,n in sorted(state.items())],'};']
    quals=['static const Qual quals[]={',*['{'+','.join(str(v).lower() if isinstance(v,bool) else str(v) for v in row)+'},' for row in q],'};']
    (BUILD/'payload.inc').write_text('\n'.join(constants+dec+initial+quals+['static const Step trace[]={',*step_code,'};','']))
    by_size={}
    for label,events in [('two_step',two),('compiled',prefix)]:
        gemms=[r for r in events if r['name'] in ('aten.addmm.default','aten.bmm.default')]
        mish=collections.Counter('x'.join(map(str,r['outputs'][0]['shape'])) for r in events if r['name']=='aten.mish.default')
        returns=sum(math.prod(r['outputs'][0]['shape'])*4 for r in gemms)
        by_size[label]={'rows':len(events),'requests':len(gemms),'return_bytes_uncompressed':returns,
                        'mish_calls_by_shape':dict(mish),'mish_elements':sum(math.prod(map(int,s.split('x')))*n for s,n in mish.items())}
    result={'payload':blobs,'declared_last_event':STOP,'verification_keys':sorted(expect),'rng_reference_transitions':qual,
            'arena_bytes':used*4,'ELF_file_cap_bytes':BUDGET,'shapes_and_size':by_size,
            'source_mailbox_events':sorted(source_rets),'module_isolation_events':[a[0] for a in q],
            'comparison_basis':'events <=34 archived source; later RNG CUDA, topk standalone CUDA scores; later mailboxes from native request-driven CPU GEMM substitution'}
    (BUILD/'manifest.json').write_text(json.dumps(result,indent=2)+'\n')
    rng=(F.parent/'rng/walker_rng.cpp').read_text()
    for name in ('log','sqrt','fma','sin','cos'):
        rng=rng.replace('std::'+name+'(', 'rng_'+name+'(')
    old='std::stable_sort(keys, keys + n, [](KeyIndex a, KeyIndex b) { return a.key < b.key; });'
    assert rng.count(old)==1
    rng=rng.replace(old,'for(int i=1;i<n;i++) {KeyIndex k=keys[i]; int j=i; while(j&&k.key<keys[j-1].key){keys[j]=keys[j-1]; --j;} keys[j]=k;}')
    (BUILD/'rng_guest.inc').write_text(rng)
    print(json.dumps(by_size), 'arena bytes',used*4)


if __name__=='__main__':main()
