"""Record actual costs, validate phase reports, and seal reproducible outputs."""
import argparse
from datetime import datetime
import jsonschema
import re

from base import *

SCHEMA=P3/"configs/task_pack/schemas/phase_status.schema.json"
MANIFEST=RUN/"manifest.json"

def file_list():
    return sorted(p for p in RUN.rglob("*") if p.is_file() and p!=MANIFEST)

def elapsed_log(path,prefix):
    hits=[l for l in path.read_text().splitlines() if l.startswith(prefix)]
    assert len(hits)==1,(path,prefix)
    return float(hits[0].split()[-1])

def budget_used():
    limit=read(LOCK)["budget"]
    commands=history()
    begins={x["id"]:x for x in commands if x["event"]=="start"}
    ends={x["id"]:x for x in commands if x["event"]=="finish"}
    with (RUN/"cost_ledger.csv").open(newline="") as f:
        raw=list(csv.DictReader(f))
    assert begins.keys()==ends.keys()=={x["id"] for x in raw}
    failed={x["id"]:int(x["exit_code"]) for x in raw if x["exit_code"]!="0"}
    assert failed=={"check_local_image":1,"build_cpu_model":1,"build_shared_rtl":1},failed
    extent=(
       min(datetime.fromisoformat(e["start"]) for e in begins.values()),
       max(datetime.fromisoformat(e["finish"]) for e in ends.values()))
    cpu=read(OUT/"CPU_FORECAST_SEAL.json")
    win=read(OUT/"WALKER119_COMPARISON.json")
    checks=[
        ("gpu_jobs",len(started("gpu_")),limit["gpu"]["starts_max"]),
        ("cpu_o3",len(started("o3_final_")),limit["cpu"]["gem5_O3_starts_max"]),
        ("cpu_functional_capture_decode",1+len(started("offline_objects_")),limit["cpu"]["functional_starts_max"]),
        ("cpu_guest_builds",len(started("build_cpu_guest")),limit["cpu"]["guest_builds_max"]),
        ("cpu_models_builds",len(started("build_cpu_model")),limit["cpu"]["model_builds_max"]),
        ("cpu_native",len(started("cpu_native_timing")),limit["cpu"]["native_timed_jobs_max"]),
        ("RTL_builds",len(started("build_shared_rtl")),limit["npu"]["RTL_builds_max"]),
        ("RTL_runs",len(started("rtl_shared_")),limit["npu"]["RTL_simulation_starts_max"]),
        ("fresh_DDR_requests64B",win["consumed_DDR_requests_64B"],limit["window"]["stock_RAM_requests_64B_max"]),
        ("window_evaluations",win["full_evaluations"],limit["window"]["event_evaluations_max"]),
        ("routine_RTL_source_payload_bytes",read(CONF/"NPU_PREDICTION_SEAL.json")["true_payload_B"],
            limit["npu"]["max_local_payload_B"]),
        ("retained_bytes",sum(p.stat().st_size for p in file_list() if "runtime" not in p.relative_to(RUN).parts),limit["retained_bytes"]),
        ("scratch_bytes",sum(p.stat().st_size for p in file_list() if "runtime" in p.relative_to(RUN).parts),limit["scratch_bytes"])]
    assert all(n<=max_n for _,n,max_n in checks)
    by_name={x["id"]:x for x in raw}
    get_wall=lambda n:float(by_name[n]["wall_time_s"])
    rtl_ns={case:elapsed_log(RAW/"P5"/("rtl_shared_"+case+".log"),"RTL simulator subprocess wall ns")
            for case in ("tail_A","replan_A","replan_B")}
    gpu_s={}
    for name in ("gpu_original_operands","gpu_new_walker"):
        log=(RAW/"P2"/f"{name}.log").read_text()
        gpu_s[name]=float(next(l.split("=",1)[1] for l in log.splitlines() if l.startswith("gpu_container_wall_s=")))
    with (OUT/"CPU_REAL_HOLDOUT.csv").open(newline="") as f:
        o3_time=sum(int(r["O3_region_host_ns"]) for r in csv.DictReader(f))
    phase= {p:{"wall_time_s":sum(float(x["wall_time_s"]) for x in raw if x["phase"]==p),
               "architectural_runs":4 if p=="P4" else len(win["new_stateful_stock_DDR"]) if p=="P3" else 0,
               "rtl_runs":3 if p=="P5" else 0,"synthesis_runs":0} for p in ("P2","P3","P4","P5")}
    return {"starts_or_bytes":{k:{"measured":n,"limit":c} for k,n,c in checks},
        "measured_host_wall_s_by_phase_sum_nonexclusive":phase,
        "wall_span_s":(extent[1]-extent[0]).total_seconds(),
        "command_wall_sum_s":sum(float(x["wall_time_s"]) for x in raw),
        "wrapper_cpu_user_system_s":sum(float(x["user_cpu_s"])+float(x["system_cpu_s"]) for x in raw),
        "max_wrapper_RSS_KiB":max(int(x["max_rss_kib"]) for x in raw),
        "logged_jobs":len(raw),"failed_technical_checks":failed,"wall_clock_limit":None,
        "GPU_container_wall_s":gpu_s,"GPU_device_hours_two_jobs":sum(gpu_s.values())/3600,
        "new_window_source_process_resources":read(RAW/"P2/walker_119/capture_resources.json"),
        "CPU_predict_and_seal_wall_s":get_wall("cpu_seal_predictions"),
        "CPU_precise_prediction_substages_ns":{**cpu["same_input_cost"],
            "backend_inputs_and_model_four_cases":sum(p["analytic_backend_host_ns"] for p in cpu["predictions"])},
        "CPU_QEMU_and_untimed_decode_wall_s":get_wall("cpu_functional_qemu")+get_wall("cpu_functional_decoder"),
        "CPU_gem5_ROI_host_ns_all_four":o3_time,
        "CPU_gem5_command_wall_s_all_four":sum(get_wall("o3_final_"+str(q)) for q in read(LOCK)["cpu"]["configurations"]),
        "RTL_simulator_process_wall_ns":rtl_ns,
        "six_window_evaluations_command_wall_s":get_wall("compare_walker_windows"),
        "scope":"Per-command wall times overlap. GPU wrappers are excluded from source compute attribution except measured separately in their logs. Phase timings and RTL spans use different scopes from one another. Final archive verification is packaging.",
        "comparison_valid_for_P8_efficiency_claim":False}

def gate(id,status,why,*files):
    return {"id":id,"result":status,"limitation":why,
          "evidence":[{"path":n,"sha256":sha(RUN/n),"description":why} for n in files]}

def claim(s,status,*ids):
    return {"claim":s,"status":status,"evidence_ids":list(ids)}

def states(p,costs):
    phase=costs["measured_host_wall_s_by_phase_sum_nonexclusive"][p]
    all_gates={
       "P2":[gate("HELDOUT_SOURCE_IDENTITY","pass","New seed, valid three-pass FP32 source and 32 exact actions.",
              "configs/NEW_WINDOW_INPUT_SEAL.json","raw/P2/walker_119/qualification.json","derived/NEW_WALKER_IR_SEAL.json")],
       "P3":[gate("MAPPED_WORK_CONSERVATION","pass","Same functional source and MAC with true SRAM tiling and per-step counting.",
              "derived/WALKER119_RECIPES.json","derived/WALKER119_PER_STEP.csv"),
             gate("SCOPED_RANK_ORDER","pass","Matched 640 KiB ahead under frozen common CPU, DDR and interconnect reference settings.",
              "configs/WALKER_TIMING_SEAL.json","derived/WALKER119_COMPARISON.json","raw/P3/WALKER119_STATEFUL_DDR.csv"),
             gate("COMPLETE_TARGET_ABSOLUTE","blocked","CPU absolute full window, target D2D timing and frequency remain unresolved.")],
       "P4":[gate("CPU_MATCHED_UNSEEN_OPERATOR","pass","Real broadcast multiply slice and four identical retired traces/outputs.",
                  "raw/P4/real_roi_provenance.json","derived/CPU_FORECAST_SEAL.json","derived/CPU_REAL_HOLDOUT.csv"),
             gate("CPU_5_PERCENT","fail","46.48% holdout error, outside the 5% limit.",
                  "derived/CPU_HOLDOUT_ADMISSION.json","derived/CPU_RESIDUAL_DIAGNOSIS.json"),
             gate("CPU_CAPACITY_DIRECTION_EVIDENCE","fail","Actual ties and no SQ saturation in this slice, so the non-tie effect gate has no evidence.",
                  "derived/CPU_HOLDOUT_ADMISSION.json","derived/CPU_RESIDUAL_DIAGNOSIS.json"),
             gate("COST_LIMITS","pass","Preregistered queues, storage and true completed transactions accounted.",
                 "configs/ROUND_LOCK.json","derived/BUDGET_USED.json","derived/EVIDENCE_AUDIT.json")],
       "P5":[gate("REAL_LOCAL_RTL","pass","Three real localized fixtures, 100 descriptors, exact data and cycles.",
                  "configs/NPU_PREDICTION_SEAL.json","derived/RTL_ROUTE_BINARY.json","derived/NPU_SHARED_ADMISSION.json"),
             gate("ASSUMED_IMPLEMENTATION_PPA","not_run","Scope is local port timing; target banks, D2D and equivalent PPA not established.")]}
    main_claims={
       "P2":[claim("32 actually observed actions and their branch stream were preserved.","supported","HELDOUT_SOURCE_IDENTITY")],
       "P3":[claim("640 KiB is faster under this new held-out pathway's scoped assumptions.","supported","SCOPED_RANK_ORDER"),
             claim("Absolute target chip time is independently calibrated.","inconclusive","COMPLETE_TARGET_ABSOLUTE")],
       "P4":[claim("The carried CPU update reaches 5% on the observed new TD segment.","contradicted","CPU_5_PERCENT"),
             claim("This CPU segment exhibits an ordering difference due to SQ capacity.","not_observed","CPU_CAPACITY_DIRECTION_EVIDENCE")],
       "P5":[claim("One-cycle DMA ownership turnaround matches the declared shared-path RTL.","supported","REAL_LOCAL_RTL"),
             claim("Whole physical target SRAM supply bandwidth, D2D and PPA are calibrated.","inconclusive","ASSUMED_IMPLEMENTATION_PPA")]}
    blockers={
       "P2":[],
       "P3":["No full target CPU, D2D and PHY matched timing, so the device times are proxies."],
       "P4":["Observed CPU slice had no SQ capacity effect; the combined Concorde model fails the independent 5% gate."],
       "P5":["Physical SRAM macro, overlapping-port validation, target link and implementation PPA evidence needed."]}
    next_steps={
       "P2":["Retain seed 119 as a separated whole-window validation record."],
       "P3":["Replace the common CPU proxy only after matching qualified CPU regions and exact target service coverage."],
       "P4":["Pair another real write-dense region that exhibits capacity sensitivity, locate the backend scheduling residual and test separate holdout."],
       "P5":["Pair target SRAM port and D2D ready/valid paths to real contention and establish actual frequency/area/energy reference."]}
    return {"schema_version":"1.0","phase":p,"run_id":RUN.name,"status":"passed" if p=="P2" else "partial",
         "scope":"2026-11-29 TD-MPC2+AdaReP CPU/sharing and independent Walker-119 validation round.",
         "gates":all_gates[p],"science_claims":main_claims[p],
         "blockers":blockers[p],"costs":phase,"next_steps":next_steps[p]}

def close():
    assert read(OUT/"EVIDENCE_AUDIT.json")["result"]=="pass"
    costs=budget_used()
    write(OUT/"BUDGET_USED.json",costs)
    schema=read(SCHEMA)
    for p in ("P2","P3","P4","P5"):
        phase=states(p,costs)
        jsonschema.validate(phase,schema)
        write(RUN/f"phases/{p}/phase_status.json",phase)
    write(MANIFEST,{"run_id":RUN.name,"initial_seal_sha256":sha(RUN/"manifest.start.json"),
       "result":"P4/P5 partial, novel Walker component ordering verified",
       "scope":"Workspace files including raw reports and bounded scratch reproducibility inputs.",
       "files":{str(p.relative_to(RUN)):{"bytes":p.stat().st_size,"sha256":sha(p)} for p in file_list()}})

def verify_archive():
    saved=read(MANIFEST)
    assert saved["initial_seal_sha256"]==sha(RUN/"manifest.start.json")
    verify(read(RUN/"manifest.start.json")["input_pins"])
    for n,m in saved["files"].items():
        p=RUN/n
        assert p.stat().st_size==m["bytes"] and sha(p)==m["sha256"],n
    for phase in ("P2","P3","P4","P5"):
        at=RUN/f"phases/{phase}"
        v=read(at/"phase_status.json")
        jsonschema.validate(v,read(SCHEMA))
        for block in v["gates"]:
            for ptr in block["evidence"]:
                assert sha(RUN/ptr["path"])==ptr["sha256"]
        assert all(Path(p).exists() for p in re.findall(r'\]\((/[^)]+)\)',(at/"PHASE_REPORT.md").read_text()))
    print("Verified 4 phase schemas, ",len(saved["files"]),"archived files and report links.",flush=True)

if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("--check",action="store_true")
    verify_archive() if a.parse_args().check else close()
