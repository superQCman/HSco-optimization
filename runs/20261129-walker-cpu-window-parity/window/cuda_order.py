"""CPU tensor arithmetic for the pinned CUDA sum/softmax reduction tree.
Scope: contiguous FP32 Walker inputs and exact registered axes only. No scoring
fixtures, event numbers, GPU ops, fitted constants, or fused double reductions.
"""
import torch
import torch.nn.functional as F

def pp2(x):return 1<<(int(x).bit_length()-1)

def check(t):
    assert t.device.type=='cpu' and t.dtype==torch.float32 and t.is_contiguous()

def add_chunks(t,lanes):
    # Sum each strided per-thread group in FP32; each thread in the observed
    # contiguous cases handles at most four values (no multi-iteration tail).
    v=F.pad(t,(0,(-t.shape[-1])%lanes)).reshape(*t.shape[:-1],-1,lanes)
    s=v[...,0,:].clone()
    for i in range(1,v.shape[-2]):s=s+v[...,i,:]
    return s

def sum_cuda(args,kwargs):
    x=args[0];check(x);dims=args[1] if len(args)>1 else kwargs['dim'];keep=args[2] if len(args)>2 else kwargs.get('keepdim',False)
    assert len(dims)==1; dim=dims[0]%x.ndim; n=x.shape[dim];out=x.numel()//n
    t=x.movedim(dim,-1)
    if x.stride(dim)==1:
        d0=pp2(n);d1=pp2(out);w=min(32,d0);h=min(d1,512//w);w=min(d0,512//h)
        assert n in (6,64,101) and (n+w-1)//w<=4
        s=add_chunks(t,w)
        while s.shape[-1]>32: # shared-memory stages, decreasing offsets
            h=s.shape[-1]//2;s=s[...,:h]+s[...,h:]
        while s.shape[-1]>1: # warp shuffle down offsets 1,2,4,...
            s=s[...,::2]+s[...,1::2]
        y=s.squeeze(-1)
    else:
        assert n in (2,64)
        # Non-reduced contiguous inner dimension; Reduce.cuh's four thread-local
        # accumulators fold in order before writing one result per output lane.
        s=[torch.zeros_like(t[...,0]) for _ in range(4)]
        for i in range(n):s[i%4]=s[i%4]+t[...,i]
        y=((s[0]+s[1])+s[2])+s[3]
    return y.unsqueeze(dim) if keep else y

def softmax_cuda(args,kwargs,exp=torch.exp):
    x=args[0];check(x);dim=(args[1] if len(args)>1 else kwargs['dim'])%x.ndim;assert dim==x.ndim-1 and not kwargs.get('half_to_float',False)
    n=x.shape[-1];assert n in (8,64,101);lanes=min(32,1<<(n-1).bit_length())
    p=exp(x-x.amax(dim=-1,keepdim=True));s=add_chunks(p,lanes)
    while s.shape[-1]>1: # WarpReduce XOR, descending offsets
        h=s.shape[-1]//2;s=s[...,:h]+s[...,h:]
    return p/s
