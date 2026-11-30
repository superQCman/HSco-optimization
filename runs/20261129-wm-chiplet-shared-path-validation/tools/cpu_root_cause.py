"""Bound the observed discrepancy by checking queue occupancy and the existing model terms."""
from collections import Counter
from statistics import median
import struct

from base import *

def examine(q,forecast):
    p=RAW/"P4"
    m=next(json.loads(line) for line in (p/f"o3_final_{q}.log").read_text().splitlines()
           if line.startswith('{"profile":'))
    history=p/f"real_sq{q}"
    records=struct.Struct("<QQQQIHBB")
    queue=Counter()
    live={}
    accepts=Counter()
    pairs={"H":[],"M":[]}
    lo,hi=m["start_ps"],m["end_ps"]
    with gzip.open(history/"stores.gz","rb") as f:
        for tick,seq,addr,key,size,sq,aux,flag in records.iter_unpack(f.read()):
            kind=chr(flag)
            if kind=="Q" and lo<tick<=hi:
                queue[sq]+=1
            if kind in ("H","M") and lo<=tick<hi:
                live[key]=(tick,kind)
                accepts[kind]+=1
            if kind=="A" and key in live:
                start,hit=live.pop(key)
                pairs[hit].append((tick-start)/m["clock_period_ps"])
    assert sum(queue.values())==m["cycles"] and max(queue)<=q
    stats={}
    for line in (history/"stats.txt").read_text().splitlines():
        row=line.split()
        if line.startswith("---------- End Simulation Statistics"):
            break
        if len(row)>2 and row[0].startswith(("system.cpu.",)):
            stats[row[0]]=row[1]
    return {"actual_max_physical_entries":max(queue),"actual_samples":dict(queue),
            "cpu_clock_ps":m["clock_period_ps"],"physical_full_samples":queue[q],
            "sq_full_event_counter":stats.get("system.cpu.rename.SQFullEvents"),
            "gem5_load_to_use_cycles_mean":stats.get("system.cpu.lsq0.loadToUse::mean"),
            "l1_data_blocked_count":stats.get("system.cpu.lsq0.blockedByCache"),
            "frozen_actual_source_body":m["cycles"],"Concorde_backend_B":forecast["B"],
            "continuously_scheduled_R":forecast["new_R"],"continuous_penalty_R_minus_H":forecast["new_R"]-forecast["new_H"],
            "correction_to_original_cycles":forecast["structural_delta_cycles"],
            "reference_store_accepts":dict(accepts),
            "correlatable_store_replies":{k:{"count":len(a),"median_cycles":median(a) if a else None} for k,a in pairs.items()},
            "unpaired_accepts_at_interval_end":len(live)}

def main():
    seal=read(OUT/"CPU_FORECAST_SEAL.json")
    verdict=read(OUT/"CPU_HOLDOUT_ADMISSION.json")
    assert not verdict["admitted"]
    rows={f["sq"]:examine(f["sq"],f) for f in seal["predictions"]}
    write(OUT/"CPU_RESIDUAL_DIAGNOSIS.json",{
      "by_capacity":rows,"new_timed_runs":0,
      "finding":"This actual issue stream does not exercise finite store capacity: no full physical samples and no change in reference window cycles. The pure backend B controls the final estimate, while the structurally scheduled R alone has an error in the opposite direction. The remaining floor/dependency/throughput discrepancy is not resolved by calibrating SQ."
    })
    print("Actual queue occupancy max",[(q,o["actual_max_physical_entries"]) for q,o in rows.items()],
          "and observed ties kept. No new performance label.",flush=True)
if __name__=="__main__":
    main()
