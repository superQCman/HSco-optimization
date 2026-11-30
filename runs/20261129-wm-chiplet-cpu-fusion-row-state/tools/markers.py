"""Partition controlled measurements at retired call stores from the existing passive traces."""
import gzip
import re
import struct
from ctx import *
from ctx import save as write_new
def save(path,value):
    if path.exists():
        assert read(path)==json.loads(json.dumps(value)),path
    else:write_new(path,value)
def main():
    dev=LOCK["development_seed"]; root=RAW/"factorial"
    disasm=(RAW/f"suite{dev}/disasm").read_text()
    def calls(fn,target):
        body=disasm.split(f" <{fn}>:\n",1)[1].split("\n\n",1)[0]
        return [int(x,16) for x in re.findall(r"^\s*([0-9a-f]+):[^\n]*\bcall\s+[0-9a-f]+\s+<"+target+">",body,re.M)]
    rowpc,=calls("evaluate","layernorm_row"); first,second=calls("run_guest","evaluate")
    times={}
    for n in [2,3,4]:
        expected=[first]+[rowpc]*n+[second]+[rowpc]*n
        times[n]={}
        for q in (15,16,17,32):
            folder=root/f"n{n}/sq{q}";ref=read(folder/"measurement.json")
            lo,hi=ref["begin"],ref["end"];markers=[]
            with gzip.open(folder/"stores.gz","rb") as f:
                for tick,seq,pc,_,_,_,squashed,kind in struct.iter_unpack("<QQQQIHBB",f.read()):
                    if lo<=tick<hi and kind==ord("C") and not squashed and pc in expected:
                        markers.append((tick,pc))
            assert [v[1] for v in markers]==expected
            starts=[lo]+[v[0] for v in markers]+[hi]
            gaps=[(b-a)//500 for a,b in zip(starts,starts[1:])]
            assert sum(gaps)==ref["cycles"] and min(gaps)>=0
            times[n][q]={"interval_cycles":gaps,"begin_ps":lo,"end_ps":hi}
    save(OUT/"ROW_MARKERS.json",{"PCs":[hex(k) for k in (first,rowpc,second)],"order":"begin, first pass-call, n layernorm row-calls, second pass-call, n layernorm row-calls, end. Timestamps are committed call stores.","partitions":times})
if __name__=="__main__":main()

