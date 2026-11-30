"""Compute fallback service replies from the actual native ELF's full requests."""
import ctypes as c
import hashlib
import json
from pathlib import Path
import struct
import subprocess

F=Path(__file__).resolve().parent
B=F/'build'; H=struct.Struct('<11I'); MAGIC=0x574b3139


def main():
    lib=c.CDLL(str(B/'broker.so'));fn=lib.mailbox_gemm;fn.restype=None
    fp=c.POINTER(c.c_float);fn.argtypes=[fp]*4+[c.c_uint]*3
    output=F/'native';output.mkdir()
    manifest=json.loads((B/'manifest.json').read_bytes())
    upstream=F.parents[1]/'20261129-wm-chiplet-shared-path-validation/raw/P2/walker_119/aten_calls.jsonl'
    with upstream.open() as f: calls={a['event_id']:a for a in (json.loads(next(f)) for _ in range(222)) if a['name']=='aten.addmm.default'}
    assert list(calls)[:5]==[5,9,20,24,28]
    expected=set(calls)-{5,9,20,24,28}; made={}
    with (output/'host.tsc').open('xb') as tsc,(output/'host.bin').open('xb') as log, (output/'mailbox.bin').open('xb') as stream:
        p=subprocess.Popen([B/'walker119','host'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=tsc)
        weights={}
        try:
            while True:
                head=p.stdout.read(H.size)
                if not head:break
                magic,kind,e,obj,count,b,w,dst,nbytes,_,_=H.unpack(head);assert magic==MAGIC
                data=p.stdout.read(nbytes);assert len(data)==nbytes
                log.write(head);log.write(data)
                if kind!=8:continue
                assert e in expected and e not in made
                r=calls[e];a=r['inputs'];ret=r['outputs'][0]
                assert (b,obj,w,dst)==(a[0]['object'],a[1]['object'],a[2]['object'],ret['object'])
                m,n=ret['shape'];k=a[1]['shape'][1];assert count==m*k and nbytes==count*4
                for q,nn in ((w,n*k),(b,n)):
                    if q not in weights:
                        spec=manifest['payload'][f'init_{q}'];raw=(F/spec['path']).read_bytes()
                        assert hashlib.sha256(raw).hexdigest()==spec['sha256']
                        weights[q]=(c.c_float*nn).from_buffer_copy(raw)
                x=(c.c_float*count).from_buffer_copy(data);y=(c.c_float*(m*n))()
                fn(x,weights[w],weights[b],y,m,n,k)
                raw=bytes(y);rep=struct.pack('<2I',e,m*n)+raw
                stream.write(rep);p.stdin.write(rep);p.stdin.flush()
                made[e]={'M':m,'N':n,'K':k,'activation_object':obj,'weight_object':w,'bias_object':b,'return_object':dst,
                         'request_full_sha256':hashlib.sha256(data).hexdigest(),'reply_full_sha256':hashlib.sha256(raw).hexdigest()}
            assert p.wait(timeout=3)==0,'guest exit'
        finally:
            if p.poll() is None:p.kill();p.wait()
    assert set(made)==expected
    (output/'broker.json').write_text(json.dumps({'kind':'native CPU substitute for NPU service; actual full guest request in, checkpoint FP64 accumulation rounded to FP32 out; no service timing claim','responses':made},indent=2)+'\n')
    print('host generated',len(made),'replies from actual guest requests')


if __name__=='__main__':main()
