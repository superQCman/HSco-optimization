"""Bounded offline source-vs-native CPU operator diagnostic. Not a CPU timing reference."""
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path
import numpy as np
import torch
from torch.utils._pytree import tree_map
sys.path.insert(0,'/reference/model_snapshot')
from capture_td import tensors, run_prefix, sha, make_env, load_cfg, set_seed, TDMPC2, ROOT
from capture_common_fp32 import CommonFP32Reference, PairedOperatorCapture, compare_passes
from mapping import gemm

HERE=Path('/audit'); OUT=HERE/'native_output'; SRC=Path('/previous'); RNG={'aten.randn.default','aten.randn_like.default','aten.exponential_.default','aten.randperm.default'}
ALLOC={'aten.empty.memory_format','aten.empty_like.default'}

def read(p):return json.loads(p.read_bytes())
def save(p,obj):
    with p.open('x') as f:json.dump(obj,f,indent=2,allow_nan=False); f.write('\n')

def cpu_inputs(values):
    stores={}
    def convert(t):
        if isinstance(t,torch.device): return torch.device('cpu')
        if not isinstance(t,torch.Tensor):return t
        s=t.untyped_storage(); key=s._cdata
        if key not in stores:
            raw=torch.empty(0,dtype=torch.uint8,device=t.device).set_(s,0,(s.nbytes(),),(1,))
            stores[key]=raw.to(device='cpu',copy=True).untyped_storage()
        return torch.empty(0,dtype=t.dtype,device='cpu').set_(stores[key],t.storage_offset(),t.size(),t.stride())
    return tree_map(convert,values)

def aliases(ts):
    seen={}; result=[]
    for t in ts:
        k=t.untyped_storage()._cdata;result.append(seen.setdefault(k,len(seen)))
    return result

def record_outputs(ref,cpu,refargs,cpuargs,undefined):
    a=list(tensors(ref));b=list(tensors(cpu));n=0;bad=0;bit=True;errors=[];h1=hashlib.sha256();h2=hashlib.sha256()
    geometry=lambda t:(t.dtype,t.shape,t.stride(),t.storage_offset())
    layout=[geometry(t) for t in a]==[geometry(t) for t in b]
    alias=aliases([*tensors(refargs),*a])==aliases([*tensors(cpuargs),*b])
    if len(a)!=len(b) or any(x.shape!=y.shape or x.dtype!=y.dtype for x,y in zip(a,b)):
        return {'state':'schema_mismatch','layout':layout,'alias':alias}
    if undefined:return {'state':'allocation_only' if layout and alias else 'layout_mismatch','layout':layout,'alias':alias}
    for x,y in zip(a,b):
        u=x.detach().cpu().contiguous().numpy();v=y.detach().contiguous().numpy()
        h1.update(u.tobytes());h2.update(v.tobytes());n+=u.size
        if np.issubdtype(u.dtype,np.floating):
            # Absolute + relative bound uses the independent source as denominator.
            match=np.isclose(v,u,rtol=1e-4,atol=1e-4,equal_nan=True)
            mask=np.isfinite(u)&np.isfinite(v)
            if mask.any(): errors.append(float(np.max(np.abs(u[mask].astype('float64')-v[mask]))))
        else:match=np.equal(u,v)
        bad+=int(u.size-np.count_nonzero(match))
    bit=h1.digest()==h2.digest()
    state='value_mismatch' if bad else ('layout_mismatch' if not (layout and alias) else ('bitwise' if bit else 'within_tolerance'))
    return dict(state=state,layout=layout,alias=alias,values=n,values_outside=bad,bytes_equal=bit,source_sha=h1.hexdigest(),native_sha=h2.hexdigest(),max_finite_abs=max(errors,default=None))

class Audit(PairedOperatorCapture):
    def __init__(self,agent,mode,stream,route):
        super().__init__(agent,mode);self.stream=stream;self.route=route;self.counts=Counter();self.cpu_rng=torch.Generator(device='cpu').manual_seed(119).get_state()
    def execute(self,func,args,kwargs):
        i=len(self.rows); name=str(func); step=self.step
        assert self.route[i][:2]==(name,step),(i,name,step,self.route[i])
        if self.route[i][2]!='CPU':return super().execute(func,args,kwargs)
        given=(args,kwargs); cargs=None; issue=None
        try:cargs=cpu_inputs(given)
        except (RuntimeError,TypeError,ValueError) as e:issue=str(e)[:500]
        ref=super().execute(func,args,kwargs)
        try:
            if issue:res={'state':'input_copy_error','reason':issue}
            else:
                if name in RNG:
                    with torch.random.fork_rng(devices=[]):
                        torch.set_rng_state(self.cpu_rng);value=func(*cargs[0],**cargs[1]);self.cpu_rng=torch.get_rng_state()
                else:value=func(*cargs[0],**cargs[1])
                res=record_outputs(ref,value,given,cargs,name in ALLOC)
        except (RuntimeError,TypeError,ValueError) as e:res={'state':'native_operator_error','reason':str(e)[:500]}
        self.counts[res['state']]+=1
        self.stream.write(json.dumps(dict(event=i,name=name,step=step,**res),allow_nan=False)+'\n')
        return ref

def main():
    import csv
    cfgdir=SRC/'configs';raw=SRC/'raw/P2/walker_119';lock=read(HERE/'NATIVE_DEV_LOCK.json'); assert os.sched_getaffinity(0)=={lock['cpu']}
    route={int(r['event']):(r['name'],int(r['step']),r['route']) for r in csv.DictReader((HERE/'EVENTS.csv').open())}
    case=read(cfgdir/'TD_SCENARIO.json');assert case['seed']==lock['seed'];case['steps']=lock['steps_from_reset']
    torch.set_num_threads(1);torch.set_num_interop_threads(1);torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False;torch.use_deterministic_algorithms(True)
    set_seed(case['seed']);checkpoint=ROOT/case['checkpoint'];assert sha(checkpoint)==case['checkpoint_sha256']
    cfg=load_cfg(case['task'],checkpoint,False);cfg.seed=case['seed'];make_env(cfg);agent=TDMPC2(cfg);agent.load(torch.load(checkpoint,map_location='cpu',weights_only=True))
    mode=CommonFP32Reference(read(cfgdir/'effective_A.json')['effective'],case['quality'])
    with (OUT/'events.jsonl').open('x',buffering=1) as stream:
        audit=Audit(agent,mode,stream,route);result=run_prefix(agent,cfg,case,capture=audit,step_observer=mode.observe)
    expected=read(raw/'trace.json');expected['steps']=expected['steps'][:2];paired=compare_passes(expected,result,0.,0.);save(OUT/'source_parity.json',paired)
    assert paired['pass'] and paired['bitwise_rollout_match'] and not mode.failures
    assert len(audit.rows)==len(route) and sum(audit.counts.values())==sum(r[2]=='CPU' for r in route.values())
    save(OUT/'status.json',dict(source_matches=True,events=len(route),cpu_differentials=dict(audit.counts),semantics='isolated real operands; neither CPU rollout nor gem5',gemm_reference=mode.counts()))
    print(audit.counts,flush=True)
if __name__=='__main__':main()
