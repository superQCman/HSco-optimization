"""Seal both CPU forecasts then score exact new region on stock O3 and native x86."""
import argparse
import math
from statistics import median, mean
import struct
import subprocess
from time import perf_counter_ns

from cpu_routing import base, old, elf, tracepath, oracle
from base import *
from capture import groups
from split_backend import inputs
from time_primary import core
from hpcg_labels import committed_macros, first_in_region

P=RAW/"P4"
ARCH=CONF/"CPU_QUEUE_ARCHITECTURES.json"
PAR=OUT/"serial_input_parity.json"
SEAL=OUT/"CPU_FORECAST_SEAL.json"
LIMIT=read(LOCK)["budget"]["cpu"]
SIZES=read(LOCK)["cpu"]["configurations"]

def evaluate_mode(binary,path,nom):
    ts=perf_counter_ns()
    run=subprocess.run([str(binary),str(path),str(nom)],check=True,text=True,capture_output=True)
    elapsed=perf_counter_ns()-ts
    decoded=[json.loads(line) for line in run.stdout.splitlines()]
    assert len(decoded)%2==0 and decoded
    with (P/f"{binary.name}_{path.stem}.log").open("x") as out:
        out.write(run.stdout)
    cells={}
    for row in decoded:
        cells.setdefault(row["case"],{})[row["mode"]]=row
    return cells,elapsed

def forecast():
    assert not started("o3_final_") and not started("cpu_native_timing")
    verify(read(RUN/"manifest.start.json")["input_pins"])
    trace=read(tracepath())
    parity=read(PAR)[old.NAME]
    assert parity["body_macros"]==len(trace["instructions"]) and not parity["timed_counts_entering_prediction"]
    binds=[
       ARCH,CONF/"TIMING.json",PAR,tracepath(),elf(),P/"guest_output.bin",WORK/"sq_concorde",
       WORK/"sq_concorde.cpp",
       OUT/f"{old.NAME}.ir.gz",OUT/f"{old.NAME}_body_uops.tsv.gz",
       OUT/"qualified_body_transactions.json.gz",RUN/"tools/run_cpu_holdout.py",RUN/"tools/build_sq_model.py"]
    timeline=[]
    t=perf_counter_ns()
    config=read(ARCH)
    clocks=read(CONF/"TIMING.json")["units"]
    svc=read(old.RELEASE/"configs/SERVICE_AND_RELEASE.json")
    hit=read(CPU/"configs/CACHE_SERVICE.json")
    svc["resident_read_cycles"]=hit["resident_ready_hit_cycles"]
    weights=read(old.BASE/"derived/calibration.json")["coefficients"]
    full=list(groups(OUT/f"{old.NAME}_body_uops.tsv.gz"))[:parity["body_macros"]]
    stores=read(OUT/"qualified_body_transactions.json.gz")
    assert len(full)==len(stores)==parity["body_macros"]
    seal_inputs_ns=perf_counter_ns()-t
    old_cfg=(JOINT/"configs/baseline_cpu_schedule.txt").read_text().splitlines()
    head=old_cfg[:3]
    code=sorted(set(parity["code_line_physical"].values()))
    head.extend((f"{len(code)} "+" ".join(map(str,code)),"0"))
    for i,q in enumerate(SIZES):
        for mode in (0,1):
            row=old_cfg[5+mode].split()
            row[0]=str(i)
            row[8]=str(q)
            head.append(" ".join(row))
    schedule=CONF/"CPU_QUEUE_SCHEDULE.txt"
    with schedule.open("x") as f:
        f.write("\n".join(head)+"\n")
    ir=OUT/f"{old.NAME}.ir.gz"
    prev,prev_ns=evaluate_mode(CONCORDE/"tools/continuous_events",ir,schedule)
    updated,updated_ns=evaluate_mode(WORK/"sq_concorde",ir,schedule)
    for i,q in enumerate(SIZES):
        t=perf_counter_ns()
        design=config["profiles"][f"sq{q}"]
        arguments=inputs(trace,full,stores,design,config,clocks,hit)
        backend=core(*arguments,design,svc,weights,parity["body_macros"])
        backend_ns=perf_counter_ns()-t
        old_R,old_H=(prev[i][j]["cycles"] for j in (0,1))
        new_R,new_H=(updated[i][j]["cycles"] for j in (0,1))
        predicted=backend+old_R-old_H
        # Only the change attributable to the updated mechanism at identical
        # inputs is added to the original backend+front-end predictor.
        delta=new_R-old_R
        assert min(new_R,new_H,predicted)>0
        timeline.append({"sq":q,"old_predict_cycles":predicted,"candidate_cycles":predicted+delta,
            "structural_delta_cycles":delta,"B":backend,"old_R":old_R,"old_H":old_H,
            "new_R":new_R,"new_H":new_H,"analytic_backend_host_ns":backend_ns,
            "reference_stream_old":prev[i][0],"reference_stream_new":updated[i][0]})
    check={i["sq"]:i for i in timeline}
    write(SEAL,{"input_pins":pins([*binds,schedule,OUT/"CPU_MECHANISM_PROVENANCE.json"]),
        "predictions":timeline,"new_fitted_coefficients":0,"same_input_cost":{"preparing_cpu_work_ns":seal_inputs_ns,
        "legacy_continuous_schedules_host_ns":prev_ns,"new_continuous_schedules_host_ns":updated_ns},
        "rank_pairs":read(LOCK)["cpu"]["rank_pairs"],"source_timed_counts_used":False})
    print("SEALED",[(k,v["old_predict_cycles"],v["candidate_cycles"]) for k,v in check.items()],flush=True)

def timed(q):
    assert_budget("o3_final_",LIMIT["gem5_O3_starts_max"])
    assert q in SIZES and SEAL.exists()
    verify(read(SEAL)["input_pins"])
    place=P/f"real_sq{q}"
    place.mkdir()
    argv=[GEM5,"-d",place,JOINT/"tools/run_o3_sq.py",ARCH,f"sq{q}",elf(),P/"guest_output.bin",
          old.PROBE,JOINT/"runtime/work/sq_probe.so",LIMIT["max_readonly_probe_rows_per_roi"]]
    print([str(v) for v in argv],flush=True)
    subprocess.run(list(map(str,argv)),check=True)

def native():
    assert_budget("cpu_native_timing",LIMIT["native_timed_jobs_max"])
    verify(read(SEAL)["input_pins"])
    measurement=subprocess.run([str(elf()),"native","timing"],capture_output=True,check=True)
    count=read(LOCK)["cpu"]["native_batches"]
    unit=struct.Struct("<4q")
    limit=count*unit.size
    assert measurement.stdout[limit:]==bytes.fromhex(oracle()) and not measurement.stderr
    intervals=[]
    for i,(start,end,empty1,empty2) in enumerate(unit.iter_unpack(measurement.stdout[:limit])):
        assert 0<start<end<empty1<empty2
        intervals.append({"sample":i,"batch_ns":end-start,"empty_bracket_ns":empty2-empty1})
    write_rows(P/"cpu_native_intervals.csv",intervals)
    calls=read(LOCK)["cpu"]["primary_holdout"]["timed_calls"]
    write(OUT/"CPU_NATIVE_PAIR.json",{"host_ns_per_call_raw_median":median(r["batch_ns"] for r in intervals)/calls,
          "empty_bracket_ns_raw_median":median(r["empty_bracket_ns"] for r in intervals),
          "cycles":None,"same_elf":sha(elf()),"calls_per_batch":calls,"batch_count":count})
    print("Native Wall clock recorded separately",len(intervals),flush=True)

def score():
    seal=read(SEAL)
    verify(seal["input_pins"])
    predictions={e["sq"]:e for e in seal["predictions"]}
    assert set(predictions)==set(SIZES)
    corpus=read(tracepath())
    counts=[sum(z[4] for z in m) for m in read(OUT/"qualified_body_transactions.json.gz")]
    archs=read(ARCH)
    records=[]
    finish=next(i for i,x in enumerate(history()) if x["event"]=="finish" and x["id"]=="cpu_seal_predictions" and x["exit_code"]==0)
    for q in SIZES:
        job=f"o3_final_{q}"
        assert next(i for i,x in enumerate(history()) if x["event"]=="start" and x["id"]==job)>finish
        place=P/f"real_sq{q}"
        marker=next(json.loads(l) for l in (P/f"{job}.log").read_text().splitlines() if l.startswith('{"profile":'))
        ini=old.config_dict((place/"config.ini").read_text())
        assert int(ini["system.cpu"]["SQEntries"])==archs["profiles"][f"sq{q}"]["store_queue"]==q
        assert marker["profile"]==f"sq{q}" and marker["clock_period_ps"]==500
        assert marker["end_ps"]-marker["start_ps"]==500*marker["cycles"]
        assert (place/"result.bin").read_bytes()==bytes.fromhex(oracle())
        meta={"trace_begin_tick":0,"roi_begin_tick":marker["start_ps"],"roi_end_tick":marker["end_ps"],
              "ticks_per_cycle":500,"probe_records":marker["commit_observer_records"]}
        commits=iter(committed_macros(place/"commits.gz",meta,set()))
        event=first_in_region(commits,corpus["roi"][0])
        for row,n in zip(corpus["instructions"],counts):
            assert event[0]==row["pc"] and event[2]==n
            event=next(commits)
        assert event[0]==corpus["roi"][1]
        for _ in commits:
            pass
        p=predictions[q]
        a=marker["cycles"]
        for key in ("old_predict_cycles","candidate_cycles"):
            assert math.isfinite(p[key]) and p[key]>0
        records.append({"sq":q,"reference_cycles":a,"prior_cycles":p["old_predict_cycles"],
            "corrected_cycles":p["candidate_cycles"],"structural_delta_cycles":p["structural_delta_cycles"],
            "prior_signed_pct":(p["old_predict_cycles"]/a-1)*100,
            "corrected_signed_pct":(p["candidate_cycles"]/a-1)*100,
            "macro_matches":len(counts),"store_uops":sum(counts),
            "O3_region_host_ns":marker["target_roi_host_ns"]})
    by={r["sq"]:r for r in records}
    signs=[]
    sign=lambda n:(n>0)-(n<0)
    for a,b in seal["rank_pairs"]:
        d={k:by[b][k]-by[a][k] for k in ("reference_cycles","prior_cycles","corrected_cycles")}
        signs.append({"from":a,"to":b,"reference_delta":d["reference_cycles"],
            "old_delta":d["prior_cycles"],"corrected_delta":d["corrected_cycles"],
            "direction_matches":sign(d["reference_cycles"])==sign(d["corrected_cycles"])})
    mape=mean(abs(r["corrected_signed_pct"]) for r in records)
    old_mape=mean(abs(r["prior_signed_pct"]) for r in records)
    directions=all(r["direction_matches"] for r in signs) and any(r["reference_delta"] for r in signs)
    write_rows(OUT/"CPU_REAL_HOLDOUT.csv",records)
    write(OUT/"CPU_HOLDOUT_ADMISSION.json",{"admitted":mape<=5 and directions,"abs_error_pct_mean":mape,
        "prior_abs_error_pct_mean":old_mape,"rank_acceptance":directions,"pair_rank":signs,
        "local_scope":"Actual 16x101 slice of event 2082, fixed portable CPU implementation across all four queue capacities. Original workload mul is 512x101; whole operators outside scope.",
        "sealed_before_O3":True,"new_fit":0,"counts_exact":True})
    print("CPU results MAPE",mape,"prior",old_mape,"direction",directions,signs,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("phase",choices=("forecast","timed","native","score"))
    p.add_argument("capacity",nargs="?",type=int)
    a=p.parse_args()
    if a.phase=="timed":
        timed(a.capacity)
    else:
        {"forecast":forecast,"native":native,"score":score}[a.phase]()
