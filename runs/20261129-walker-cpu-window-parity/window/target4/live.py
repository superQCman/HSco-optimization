"""Two separate live rollouts: pure source oracle OR CPU operators + real NPU GEMM.
A CUDA tensor may be a carrier to the unmodified controller. There is no oracle
argument to target.execute, and no recorded CPU output is used by this runner.
"""
import hashlib
import json
import struct
import sys
import time
from collections import Counter
from pathlib import Path
import numpy as np
import torch
from torch.utils._pytree import tree_map
sys.path[:0]=['/reference/model_snapshot','/shared/tools','/rng','/selection']
from capture_td import OperatorCapture, ROOT, TDMPC2, tensors, dtype, load_cfg, make_env, run_prefix, set_seed, sha
from capture_common_fp32 import CommonFP32Reference, step_state
from mapping import gemm

OUT=Path('/out'); SHARED=Path('/shared'); RNG={'aten.randn_like.default','aten.randn.default','aten.randperm.default','aten.exponential_.default'}
CHOICES={'aten.topk.default','aten.argmax.default','aten.index_select.default','aten.index.Tensor','aten.max.dim'}

def read(p):return json.loads(p.read_bytes())
def save(p,v):
    with p.open('x') as f: json.dump(v,f,indent=2,allow_nan=False);f.write('\n')
def raw_store(t):
    s=t.untyped_storage()
    return torch.empty(0,dtype=torch.uint8,device=t.device).set_(s,0,(s.nbytes(),),(1,))
def view(s,t,device):return torch.empty(0,dtype=t.dtype,device=device).set_(s,t.storage_offset(),t.size(),t.stride())

def bridge(func,args,kwargs,solver):
    # Preserve within-call aliases/offsets and propagate in-place changes to
    # all extant logical views via their original backing store. Each fresh
    # CPU input is copied from the TARGET'S immediately previous live output.
    forward={};back={}
    def tocpu(t):
        if isinstance(t,torch.device):return torch.device('cpu')
        if not isinstance(t,torch.Tensor):return t
        s=t.untyped_storage();key=s._cdata
        if key not in forward:
            u=raw_store(t).to(device='cpu',copy=True);forward[key]=u;back[u.untyped_storage()._cdata]=t
        return view(forward[key].untyped_storage(),t,'cpu')
    a,k=tree_map(tocpu,(args,kwargs)); target=solver(func,a,k)
    fields={f.name:(args[i] if i<len(args) else kwargs[f.name]) for i,f in enumerate(func._schema.arguments) if i<len(args) or f.name in kwargs}
    out_device=fields.get('device') or next((t.device for t in tensors((args,kwargs))), torch.device('cpu'))
    for fld in func._schema.arguments:
        if fld.alias_info and fld.alias_info.is_write and fld.name in fields:
            for original in tensors(fields[fld.name]): raw_store(original).copy_(forward[original.untyped_storage()._cdata])
    def fromcpu(t):
        if not isinstance(t,torch.Tensor):return t
        assert t.device.type=='cpu';key=t.untyped_storage()._cdata
        if key not in back:back[key]=raw_store(t).to(device=out_device,copy=True)
        owner=back[key];return view(owner.untyped_storage(),t,owner.device)
    return tree_map(fromcpu,target)

def geometry(t):return [str(t.dtype),list(t.shape),list(t.stride()),t.storage_offset()]

class WalkerRun(OperatorCapture):
    def __init__(self,agent,mode,which,seed,stream):
        super().__init__(agent);self.mode=mode;self.which=which;self.seed=seed;self.stream=stream;self.ordinals=Counter();self.rng=None;self.samples={};self.counts=Counter()
        if which=='target':
            from walker_rng import Sampler
            from walker_topk import topk
            self.rng=Sampler(seed,0);self.topk=topk
    def solve(self,f,a,k):
        name=str(f)
        if name in RNG:return self.rng.apply(f,a,k)
        if name=='aten.topk.default':return self.topk(a,k)
        if self.variant=='ordered_math':
            from special import apply
            from cuda_order import softmax_cuda
            sm={'aten.exp.default':0,'aten.log.default':1,'aten.tanh.default':2,'aten.mish.default':3}
            if name in sm:return apply(sm[name],a[0])
            if name=='aten._softmax.default':return softmax_cuda(a,k,lambda x:apply(0,x))
        if self.variant in ('order','order_norm','ordered_math'):
            from cuda_order import sum_cuda,softmax_cuda
            if name=='aten.sum.dim_IntList':return sum_cuda(a,k)
            if name=='aten._softmax.default':return softmax_cuda(a,k)
            if self.variant in ('order_norm','ordered_math') and name=='aten.native_layer_norm.default':
                from row_math import layer_norm
                return layer_norm(a,k)
        return f(*a,**k)
    def execute(self,f,args,kwargs):
        name=str(f); inp=list(tensors((args,kwargs))); spec=gemm(name,[(list(t.shape),dtype(t)) for t in inp],kwargs)
        ord_=self.ordinals[self.step];self.ordinals[self.step]+=1; start=time.monotonic_ns();old_offset=None
        if name in RNG:
            old_offset=torch.cuda.default_generators[0].get_offset()
            if self.rng is not None:assert self.rng.offset==old_offset,('untracked_rng_transition',self.rng.offset,old_offset)
        if self.which=='source' or spec is not None:
            result=self.mode.__torch_dispatch__(f,(),args,kwargs)
        else:
            result=bridge(f,args,kwargs,self.solve)
            if name in RNG:torch.cuda.default_generators[0].set_offset(self.rng.offset)
        outs=list(tensors(result));route='npu' if spec is not None else 'cpu';self.counts[(self.step,route)]+=1
        e=dict(step=self.step,ordinal=ord_,capture_event=len(self.rows),stage=self.stage,name=name,route=route,inputs=[geometry(t) for t in inp],outputs=[geometry(t) for t in outs]);
        key=f'{self.step}_{ord_}';selected=[]
        if name in RNG:
            e['rng_offsets']=[old_offset,torch.cuda.default_generators[0].get_offset()];selected=[('sample',outs[0])]
        elif name=='aten.topk.default':selected=[('scores',inp[0]),('values',outs[0]),('indices',outs[1])]
        elif name in CHOICES:selected=[(f'indices_{i}',t) for i,t in enumerate(inp+outs) if t.dtype in (torch.int32,torch.int64,torch.bool) and t.numel()<=2048]
        elif self.stage=='monitor' and name=='aten.stack.default':selected=[('monitor',outs[0])]
        for field,t in selected:self.samples[key+'_'+field]=t.detach().cpu().contiguous().numpy().copy()
        e['checks']=[field for field,_ in selected];self.stream.write(json.dumps(e,separators=(',',':'))+'\n');return result


def main(which):
    assert which in ('target','source') and torch.cuda.device_count()==1
    base=read(SHARED/'configs/TD_SCENARIO.json');assert base['seed']==119;case=dict(base,steps=2)
    torch.set_num_threads(1);torch.set_num_interop_threads(1);torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False;torch.use_deterministic_algorithms(True)
    checkpoint=ROOT/case['checkpoint'];assert sha(checkpoint)==case['checkpoint_sha256'];set_seed(case['seed']);cfg=load_cfg(case['task'],checkpoint,False);cfg.seed=case['seed'];make_env(cfg);agent=TDMPC2(cfg);agent.load(torch.load(checkpoint,map_location='cpu',weights_only=True));mode=CommonFP32Reference(read(SHARED/'configs/effective_A.json')['effective'],case['quality'])
    with (OUT/'calls.jsonl').open('x',buffering=1) as s:
        runner=WalkerRun(agent,mode,which,case['seed'],s);runner.variant=sys.argv[2] if len(sys.argv)>2 else 'baseline'
        if runner.variant=='ordered_math':
            from refined_rng import Sampler
            runner.rng=Sampler(case['seed'],0)
        def observe(controller,env):
            rec={'controller_state_sha256':step_state(controller,env),'aten_calls':runner.ordinals[runner.step]}
            if which=='source':
                rec['operator_sha256']=mode.step_hash.hexdigest();mode.step_hash=hashlib.sha256();mode.step_calls=0
            return rec
        try:rollout=run_prefix(agent,cfg,case,capture=runner,step_observer=observe)
        finally:
            np.savez(OUT/'selection_and_rng.npz',**runner.samples)
    assert not mode.failures,dict(mode.failures)
    save(OUT/'rollout.json',rollout);save(OUT/'route.json',{'kind':which,'by_step_route':[[*k,v] for k,v in runner.counts.items()],'npu':mode.counts(),'final_cpu_sampler_offset':None if runner.rng is None else runner.rng.offset,'no_oracle_cpu_outputs':True,'timing_scope':'native functional bridge only, cannot serve as gem5 timing or speedup'})

if __name__=='__main__':main(sys.argv[1])
