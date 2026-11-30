import ctypes as C
from pathlib import Path
import torch
fn=C.CDLL(str(Path(__file__).resolve().with_name('librowmath.so'))).row_math
fn.restype=None;fn.argtypes=[C.c_void_p]*6+[C.c_int,C.c_int,C.c_float]
def layer_norm(args,kwargs):
    x,shape=args[:2];size=x.shape[-1];assert list(shape)==[size] and size in (256,512) and x.is_contiguous() and x.device.type=='cpu' and x.dtype==torch.float32
    g=args[2] if len(args)>2 else kwargs.get('weight');b=args[3] if len(args)>3 else kwargs.get('bias');eps=args[4] if len(args)>4 else kwargs.get('eps',1e-5)
    for t in (g,b):assert t is None or (t.device.type=='cpu' and t.dtype==torch.float32 and t.is_contiguous() and t.numel()==size)
    y=torch.empty_like(x);m=torch.empty((*x.shape[:-1],1),dtype=x.dtype);r=torch.empty_like(m)
    fn(*[t.data_ptr() if t is not None else None for t in (x,g,b,y,m,r)],x.numel()//size,size,eps)
    return y,m,r
