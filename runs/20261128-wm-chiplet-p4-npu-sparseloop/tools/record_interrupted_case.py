"""Retain an externally observed session exit with unknown wall/CPU consumption."""
import csv
import json
from datetime import datetime, timezone, timedelta

from common import RAW, RUN, read, write

def main():
    job="paper_exact_l07_parallel"
    out=RAW/"paper_exact_masks_optimized/009_fig12_uniform_actual__L07__actual_data"
    log=RAW/f"{job}.log"
    timing=RAW/f"{job}.time"
    commands=RUN/"commands.log"
    events=[json.loads(line) for line in commands.read_text().splitlines()]
    events=[event for event in events if event["id"]==job]
    assert len(events)==1 and events[0]["event"]=="start"
    assert log.stat().st_size==timing.stat().st_size==0
    assert not (out/"status.json").exists() and not (out/"timeloop-model.stats.txt").exists()
    observed=datetime.now(timezone(timedelta(hours=8))).isoformat()
    exit_code=143
    scope="Unified execution session 10507 reported exit 143 with empty wrapper output; no matching local worker was alive at the post-exit check. Root cause and consumption before interruption are unknown."
    attempts=len(list((RAW/"paper_exact_masks_optimized").glob("*/execution.json")))
    assert attempts==read(RUN/"configs/EXACT_MASK_BUDGET_LOCK.json")["new_author_case_launches_max"]
    outcome={"case": read(out/"execution.json")["case"],"status":exit_code,"has_stats":False,
             "classification":"interrupted_without_stats", "observed":observed, "evidence":scope}
    write(out/"status.json",outcome)
    event={"event":"finish","id":job,"finish_observed":observed,
           "exit_code":exit_code,"wall_time_s":None,"posthoc_observation":scope}
    with commands.open("a") as stream:
        stream.write(json.dumps(event)+"\n")
    with (RUN/"cost_ledger.csv").open("a",newline="") as stream:
        row=("P4",job,exit_code,"","","","",events[0]["start"],str(log.relative_to(RUN)))
        csv.writer(stream).writerow(row)
    write(RUN/"derived/L07_INTERRUPTION.json",{"job":job,"complete":False,"exit_code":exit_code,
          "wall_time_s":None,"cpu_time_s":None,"observed":observed,
          "cause":None,"evidence":scope,"remaining_launches_in_frozen_mask_queue":0})
    print(scope)

if __name__=="__main__":
    main()

