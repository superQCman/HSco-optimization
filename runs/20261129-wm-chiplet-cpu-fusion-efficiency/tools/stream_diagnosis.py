"""Last two registered diagnostic starts. Whole-ROI counters and a bounded store-queue trace."""
from ctx import *
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from statistics import median
import gzip
import struct
L=read(CONF/"FULL_LN_DIAGNOSTIC_LOCK.json")
KEYS=("system.cpu.rename.SQFullEvents","system.cpu.dcache.WriteReq.accesses::total","system.cpu.dcache.WriteReq.misses::total",
      "system.cpu.dcache.demandMisses::total","system.l2.demandMisses::total","system.l3.demandMisses::total","system.cpu.numCycles",
      "system.cpu.commitStats0.numInsts","system.cpu.commitStats0.numOps")
def run(q):
    suite=RAW/"suite137";desc=read(suite/"parity.json")["segment_hashes"][:2];assert desc[-1]["id"]==L["case"]
    n=sum(z["bytes"] for z in desc);ref=read(RAW/f"direct_sq{q}/reference.json");d=RAW/f"stream_ln_sq{q}";d.mkdir()
    args=["taskset","-c",LOCK["budget"]["host_cpus"][L["q"].index(q)],GEM,"-d",d,R/"tools/capacity_probe_o3.py",CONF/"ARCH.json",q,
        suite/"walker",ref["argv"],JOINT/"runtime/work/sq_probe.so",L["max_records_per_probe"],n,1,L["sample_queue_cycles_from_roi_begin"]]
    with (RAW/"diagnostic_launches.jsonl").open("a") as f:f.write(json.dumps({"role":"full_ln_failure","q":q,"case":L["case"],"argv":list(map(str,args))})+"\n")
    with (d/"gem5.log").open("xb") as f:cmd(args,stdout=f,stderr=subprocess.STDOUT)
    measurement=read(d/"measurement.json");target=ref["rows"][1]
    assert target["id"]==L["case"] and all(measurement[k]==target[k] for k in ("begin","end","cycles"))
    with (d/"first_output.bin").open("rb") as f:
        assert all(hashlib.sha256(f.read(z["bytes"])).hexdigest()==z["output_sha256"] for z in desc) and not f.read(1)
    stats={};s=(d/"stats.txt").read_text().split("End Simulation Statistics")[0]
    for line in s.splitlines():
        t=line.split()
        if len(t)>1 and t[0] in KEYS:stats[t[0]]=int(t[1])
    # Absent counters are explicitly unknown, never inferred zero.
    for k in KEYS:stats.setdefault(k,None)
    occ=Counter();accept=Counter();pending={};services=[]
    for tick,seq,addr,key,size,entries,eligible,kind in struct.iter_unpack("<QQQQIHBB",gzip.decompress((d/"stores.gz").read_bytes())):
        kind=chr(kind)
        if kind=="Q" and measurement["begin"]<tick<=measurement["sample_end"]:occ[entries]+=1
        if kind in ("H","M"):
            accept[kind]+=1;pending[key]=(tick,kind)
        elif kind=="A" and key in pending:
            st,op=pending.pop(key);services.append((tick-st)//500)
    assert L["sample_queue_cycles_from_roi_begin"]-1<=sum(occ.values())<=L["sample_queue_cycles_from_roi_begin"]
    return {"measurement":measurement,"matched_full_reference_and_output":True,"whole_roi_counters":stats,
        "sampled_cycles":sum(occ.values()),"sampled_full_occupancy":occ[q],"sampled_max_entries":max(occ),"sampled_occupancy":dict(occ),
        "sampled_write_accepts_hits_misses":[accept["H"],accept["M"]],"sampled_matched_replies":len(services),
        "sampled_median_write_service_cycles":median(services) if services else None}
def main():
    file=RAW/"diagnostic_launches.jsonl";used=sum(1 for _ in file.open())
    assert used+len(L["q"])<=LOCK["budget"]["extra_diagnostic_o3_starts_max"]
    with ThreadPoolExecutor(2) as pool:raw=dict(zip(L["q"],pool.map(run,L["q"])))
    p=read(OUT/"FORECAST_SEAL.json")["predictions"][L["case"]];a,b=L["q"]
    ga,gb=[raw[q]["measurement"]["cycles"] for q in (a,b)]
    dist=lambda x,y:100*(x-y)/max(x,y)
    save(OUT/"FULL_LN_DIAGNOSIS.json",{"scope":"Post-score evidence only; the queue sample covers the first 8192 cycles, other listed counters cover the entire ROI.",
        "case":L["case"],"observations":raw,"gem5_gap_pct":dist(ga,gb),"fused_gap_pct":dist(p[str(a)]["fused"],p[str(b)]["fused"]),
        "gem5_delta_cycles":ga-gb,"fused_delta_cycles":p[str(a)]["fused"]-p[str(b)]["fused"]})
    print("Validated identical full operator markers and real output for the two remaining probe starts.")
if __name__=="__main__":main()
