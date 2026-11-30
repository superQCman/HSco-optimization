"""Read-only post-score localization via accepted request ID, reply and committed store PC."""
from paths import *
import struct
from collections import Counter
import re

assert (OUT/"ACCEPTANCE.json").exists()
data={}
for n,case in CASES.items():
    if case["family"]!="multiply": continue
    raw=RAW/n
    dis=(raw/"disassembly.txt").read_text()
    symbol=next(line for line in (raw/"guests"/(n+".symbols")).read_text().splitlines() if line.endswith(" run_guest"))
    base=int(symbol.split()[0],16)
    pcs=[]
    for target in ("run_guest","broadcast_mul"):
        matches=re.findall(r"^\s*([a-f0-9]+):.*\bcall\s+[a-f0-9]+ <"+target+r">",dis,re.M)
        pcs.append(next(int(pc,16) for pc in matches if (int(pc,16)<base if target=="run_guest" else int(pc,16)>=base)))
    data[n]={}
    for q in LOCK["calibration_sq"] if case["split"]=="calibration" else LOCK["test_sq"]:
        d=raw/f"sq{q}"
        m=next(json.loads(l) for l in (d/"stdout.log").read_text().splitlines() if l.startswith('{"profile"'))
        lo,hi,period=m["start_ps"],m["end_ps"],m["clock_period_ps"]
        events=list(struct.iter_unpack("<QQQQIHBB",gzip.decompress((d/"stores.gz").read_bytes())))
        pc_by_seq={s:pc for tick,s,pc,key,sz,occ,aux,k in events if chr(k)=="C"}
        accepted={r[3]:r for r in events if chr(r[-1]) in ("H","M") and lo<=r[0]<hi}
        pairs=[]
        for tick,seq,addr,key,sz,occ,aux,k in events:
            if chr(k)!="A" or key not in accepted: continue
            start,_,a,key,sz0,_,_,k0=accepted[key]
            assert (addr,sz)==(a,sz0)
            pc=pc_by_seq.get(seq)
            if pc not in pcs: continue
            pairs.append({"call_pc":hex(pc),"physical_page_offset":hex(a%4096),"physical_line":a//64,
                          "bytes":sz,"op":"x86 call / stack return address","l1_accept":chr(k0),"cycle":(start-lo)//period,
                          "reply_cycle":(tick-lo)//period,"latency_cycles":(tick-start)//period})
        assert [int(v["call_pc"],16) for v in pairs]==pcs and all(v["bytes"]==8 for v in pairs)
        full=[(r[0]-lo)//period for r in events if chr(r[-1])=="Q" and lo<r[0]<=hi and r[5]==q]
        data[n][q]={"entry_stores":pairs,"entry_stores_share_line":pairs[0]["physical_line"]==pairs[1]["physical_line"],
            "accepted_store_misses":sum(r[-1]==ord("M") for r in accepted.values()),"full_samples":len(full),
            "first_full_cycle":min(full) if full else None,"last_full_cycle":max(full) if full else None,
            "gem5_argv_length":len(str(raw/"guests"/n)),"post_score_only":True}
save(OUT/"STACK_ENTRY_DIAGNOSIS.json",data)
print("Recovered same static call PCs from commit sequence and request/reply pairs.",flush=True)
for n,item in data.items():
    print(n,item[4])
