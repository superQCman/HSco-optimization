"""Detach actual GEMM work and request bytes from all modeled timing."""
import gzip
import hashlib
from collections import Counter, defaultdict
from itertools import groupby

from common import *

SERIAL_CPU={"compute","dram_read","dram_write"}

def profile(n,nodes,steps):
    source=NPU/f"derived/replay_{n}/physical_events.jsonl.gz"
    classes={}
    sequence=[]
    proxy=[0]*len(steps)
    ids=set()
    counts=Counter()
    last_end=0
    latency_old={}
    with gzip.open(source,"rt",encoding="utf8") as stream:
        records=(json.loads(line) for line in stream)
        for op,group in groupby(records, key=lambda e:e["op"]):
            body=list(group)
            assert op not in ids and all(e["op"]==op for e in body)
            ids.add(op)
            mn=min(e["start"] for e in body)
            mx=max(e["finish"] for e in body)
            assert mn>=last_end
            last_end=mx
            if op is None:
                assert mx==0
                continue
            step=nodes[op]["logical_step"]
            counts["logical_batches"]+=1
            stages={e["id"]:e for e in body}
            notices=[e for e in body if e["kind"]=="logical_done"]
            assert len(notices)==1 and all(len(e["deps"])<=len(body)+20 for e in notices)
            cpu_ticks=sum(e["finish"]-e["start"] for e in body
                          if e["resource"]=="cpu" or (e["resource"]=="dram" and "block" not in e))
            proxy[step]+=cpu_ticks
            by_block=defaultdict(dict)
            for e in body:
                if "block" in e:
                    kind=e.get("direction",e["kind"]) if e["kind"]=="d2d_message" else e["kind"]
                    assert kind not in by_block[tuple(e["block"])]
                    by_block[tuple(e["block"])][kind]=e
            if not by_block:
                assert mx-mn==cpu_ticks,(op,mx-mn,cpu_ticks)
                continue
            counts["npu_ops"]+=1
            ordered=[]
            for block,chain in by_block.items():
                _,m0,m1,n0,n1,k=block
                read_e=chain["dram_read"]
                write_e=chain["dram_write"]
                r=read_e["payload_bytes"]
                w=write_e["payload_bytes"]
                bias=int(read_e["operand_bytes"][2]>0)
                m,ncol=m1-m0,n1-n0
                compute=chain["npu_compute"]
                assert compute["macs"]==m*ncol*k and w==m*ncol*4
                row={"tile":compute["tile"],"shape":[m,ncol,k,bias],
                     "read_B":r,"write_B":w}
                chain_ids=[chain[q]["id"] for q in ("configuration","dram_read","dma_read","npu_compute","dma_write","dram_write")]
                rlink,wlink=(chain[direction]["id"] for direction in ("cpu_to_npu","npu_to_cpu"))
                all_ids=chain_ids[:2]+[rlink]+chain_ids[2:5]+[wlink,chain_ids[-1]]
                assert all(stages[p]["deps"]==[q] for q,p in zip(all_ids,all_ids[1:]))
                assert stages[rlink]["wire_bytes"]==32+((r+31)//32)*32
                assert stages[wlink]["wire_bytes"]==32+((w+31)//32)*32
                ordered.append((chain["configuration"]["id"],row,all_ids))
                counts["npu_macs"]+=compute["macs"]
                counts["npu_blocks"]+=1
                counts["read_B"]+=r
                counts["write_B"]+=w
            ordered.sort()
            rows=[row for _,row,_ in ordered]
            sig=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()[:20]
            if sig not in classes:
                classes[sig]=rows
            assert classes[sig]==rows
            sequence.append({"op":op,"step":step,"branch":steps[step]["path"],"recipe":sig})
            latency_old[op]={"old_npu_span_ticks":mx-mn-cpu_ticks,
                    "events":[{"ids":v,"actual_ready_ticks":[stages[i]["ready"]-mn for i in v],
                                "old_start_ticks":[stages[i]["start"]-mn for i in v],
                                "old_finish_ticks":[stages[i]["finish"]-mn for i in v]} for _,__,v in ordered]}
            # The prior action-ready boundaries certify that the original
            # control-admission policy serialized CPU-only and GEMM batches.
    exp=read(NPU/f"derived/replay_{n}/evaluation_result.json")["conditional_event_replay"]["traffic_and_work"]
    assert counts["npu_blocks"]==exp["gemm_blocks"] and counts["npu_macs"]==exp["npu_macs"]
    assert counts["read_B"]==exp["dma_read_payload_bytes"] and counts["write_B"]==exp["dma_write_payload_bytes"]
    assert counts["read_B"]+counts["write_B"]==exp["d2d_message_payload_bytes"]
    return {"classes":classes,"sequence":sequence,"total":dict(counts),"source_sha256":digest(source)}, proxy, latency_old

def main():
    base=read(LOGIC)
    nodes={e["event_id"]:e for e in base["nodes"]}
    steps=read(P3/"raw/P2/td_capture/trace.json")["steps"]
    assert len(steps)==32 and any(s["path"]=="reuse" for s in steps)
    a,ap,ao=profile("A",nodes,steps)
    b,bp,bo=profile("B",nodes,steps)
    assert ap==bp,"shared CPU time not common"
    assert [x["op"] for x in a["sequence"]]==[x["op"] for x in b["sequence"]]
    assert a["total"]["npu_macs"]==b["total"]["npu_macs"]
    pairs=list(zip(a["sequence"],b["sequence"]))
    rp=next(x for x,y in pairs if x["step"]>0 and x["branch"]=="replan"
            and len(a["classes"][x["recipe"]])>=2 and x["recipe"]!=y["recipe"])
    ru=next(x for x,y in pairs if x["branch"]=="reuse" and len(a["classes"][x["recipe"]])>=2)
    mini=[a["sequence"][0],rp,ru]
    assert mini[0]["op"]==5
    write(OUT/"WINDOW_NEUTRAL_WORK.json",{"timing_fields_imported":False,"trace_sha256":digest(LOGIC),
          "step_branch":[{"step":s["step"],"path":s["path"],"reason":s["reason"]} for s in steps],
          "tracks":{"A":a,"B":b},"local_strata":mini,
          "semantics":"Same serialized logical admission and versions. NPU recipes ordered by originally emitted event IDs, not execution timestamps. Real payload and shape, new packed target addresses."})
    write(OUT/"CPU_COMMON_PROXY.json",{"shared_cpu_proxy_ticks_old":ap,"common_source_tick_hz":CLOCK,
          "symbolic_window":"C + sum(qualified candidate-specific NPU recipes). Prior CPU compute/DRAM used only for a labeled absolute proxy. Physical CPU stage not available as a fully qualified timing result."})
    write(OUT/"BASELINE_STORAGE_STRATA.json",{"A":{str(item["op"]):ao[item["op"]] for item in mini},
          "B":{str(item["op"]):bo[item["op"]] for item in mini}})
    print("Timing-free intents complete",len(a["sequence"]),len(a["classes"]),len(b["classes"]),mini,flush=True)

if __name__=="__main__":
    main()

