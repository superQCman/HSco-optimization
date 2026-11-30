# Compare the actual 4 flattened dev kernel payloads against independent source bytes.
import ctypes as C
import hashlib,json
from pathlib import Path
here=Path(__file__).resolve().parent;src=here.parents[1]/'20261129-walker-cpu-window-admission/functional/raw/source';tree=json.loads((src/'capture.json').read_text())['tensors'];fn=C.CDLL(str(here/'librowmath.so')).row_math;fn.argtypes=[C.c_void_p]*6+[C.c_int,C.c_int,C.c_float];fn.restype=None
report=[]
for i,ev in tree.items():
    if ev['name']!='aten.native_layer_norm.default':continue
    def buf(t):
        p=(src/(t['sha256']+'.bin')).read_bytes();assert hashlib.sha256(p).hexdigest()==t['sha256'];return (C.c_float*(len(p)//4)).from_buffer_copy(p)
    x,g,b=map(buf,ev['inputs']);refs=list(map(buf,ev['outputs']));outs=[type(t)() for t in refs];m=len(x)//len(g);fn(x,g,b,*outs,m,len(g),1e-5)
    metrics=[]
    for t,u in zip(refs,outs):
        ae=[abs(a-b) for a,b in zip(t,u)];metrics.append(dict(n=len(t),bitwise=sum(bytes(t)[k:k+4]==bytes(u)[k:k+4] for k in range(0,4*len(t),4)),max_abs=max(ae)));assert all(abs(a-b)<=1e-5+4e-5*abs(a) for a,b in zip(t,u))
    report.append(dict(event=i,outputs=metrics))
print(json.dumps(report,indent=2))
