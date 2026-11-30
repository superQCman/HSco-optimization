"""Observe the real short LayerNorm on which the sealed 16/32 latency order failed."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import struct
from statistics import median
from ctx import *
L=read(CONF/"ERROR_DIAGNOSTIC_LOCK.json");pair=L["sq"]
def one(q):
    suite=RAW/"suite137";m=read(suite/"parity.json")["segment_hashes"][0];assert m["id"]==L["case"]
    d=RAW/f"short_ln_sq{q}";d.mkdir();ref=read(RAW/f"direct_sq{q}/reference.json")
    target=ref["rows"][0];assert target["id"]==L["case"]
    args=["taskset","-c",L["active_host_cpus"][pair.index(q)],GEM,"-d",d,R/"tools/capacity_probe_o3.py",CONF/"ARCH.json",q,
        suite/"walker",ref["argv"],JOINT/"runtime/work/sq_probe.so",L["max_buffer_records"],m["bytes"]]
    with (RAW/"diagnostic_launches.jsonl").open("a") as f:f.write(json.dumps({"role":"short_ln_failure","q":q,"case":m["id"],"argv":list(map(str,args))})+"\n")
    with (d/"gem5.log").open("xb") as f:cmd(args,stdout=f,stderr=subprocess.STDOUT)
    measurement=read(d/"measurement.json");assert all(target[k]==measurement[k] for k in ("cycles","begin","end"))
    assert sha(d/"first_output.bin")==m["output_sha256"]
    counts=Counter();occ=Counter();waiting={};services=[];lo,hi=measurement["begin"],measurement["end"]
    for tick,seq,addr,key,size,entries,eligible,kind in struct.iter_unpack("<QQQQIHBB",gzip.decompress((d/"stores.gz").read_bytes())):
        kind=chr(kind)
        if kind=="Q" and lo<tick<=hi:occ[entries]+=1
        if lo<=tick<hi and kind in ("H","M","I","C","N"):
            counts[kind]+=1
            if kind in ("H","M"):waiting[key]=(tick,kind)
        if kind=="A" and key in waiting:
            start,op=waiting.pop(key);services.append((op,(tick-start)/500))
    assert sum(occ.values())==target["cycles"]
    stats=(d/"stats.txt").read_text().split("End Simulation Statistics")[0]
    rename=next((l.split()[1] for l in stats.splitlines() if l.split()[:1]==["system.cpu.rename.SQFullEvents"]),None)
    return {"bounds":measurement,"output_verified":True,"queue_histogram":dict(occ),"max_physical_occupancy":max(occ),
        "physical_full_cycles":occ[q],"rename_SQFullEvents":int(rename) if rename is not None else None,
        "observed_store_accepts_hits_misses":[counts["H"],counts["M"]],"matched_replies":len(services),"unreturned_at_probe_end":len(waiting),
        "median_reply_cycles":median(x[1] for x in services) if services else None,"dispatched_store_uops":counts["I"],"committed_store_uops":counts["C"]}
def main():
    initial=sum(1 for l in (RAW/"diagnostic_launches.jsonl").open())
    assert initial+len(pair)<=LOCK["budget"]["extra_diagnostic_o3_starts_max"]
    assert not (OUT/"SHORT_LN_DIAGNOSIS.json").exists()
    with ThreadPoolExecutor(2) as ex:obs=dict(zip(pair,ex.map(one,pair)))
    pred=read(OUT/"FORECAST_SEAL.json")["predictions"][L["case"]]
    c0={q:read(RAW/f"direct_sq{q}/reference.json")["rows"][0]["cycles"] for q in (4,16,32)}
    save(OUT/"SHORT_LN_DIAGNOSIS.json",{"role":"diagnosis on completed holdout, zero feedback to predictions","case":L["case"],"observations":obs,
        "actual_16_vs_32_cycles":c0[16]-c0[32],"actual_16_vs_32_fraction_of_4_vs_32":(c0[16]-c0[32])/(c0[4]-c0[32]),
        "pure_16_vs_32_cycles":pred["16"]["pure"]-pred["32"]["pure"],
        "fused_16_vs_32_cycles":pred["16"]["fused"]-pred["32"]["fused"],"transferred_16_fraction":pred["16"]["shape_fraction"],
        "limit":"Q-full samples and rename SQFullEvents have different definitions and neither is the causal exposed cycle loss."})
    print("Matched original first full-suite ROI ticks and output with passive SQ probes.",pair)
if __name__=="__main__":main()
