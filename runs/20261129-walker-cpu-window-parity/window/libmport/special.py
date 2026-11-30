from pathlib import Path
import ctypes as C
import torch
f=C.CDLL(str(Path(__file__).resolve().with_name('libwalker_rng.so'))).walk_math
f.restype=None;f.argtypes=[C.c_int,C.c_void_p,C.c_void_p,C.c_size_t]
def apply(mode,x):
    assert x.device.type=='cpu' and x.dtype==torch.float32
    x=x.contiguous();out=torch.empty_like(x);f(mode,x.data_ptr(),out.data_ptr(),x.numel());return out
