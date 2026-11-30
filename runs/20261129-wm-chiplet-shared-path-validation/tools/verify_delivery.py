"""Reconcile immutable inputs, admissions and the new-window action timings."""
from collections import Counter
from math import isclose
from statistics import mean

from base import *

def records(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))

def main():
    original=read(RUN/"manifest.start.json")
    assert original["budget_sha256"]==sha(LOCK)
    verify(original["input_pins"])
    for path in (CONF/"NEW_WINDOW_INPUT_SEAL.json",OUT/"NEW_WALKER_IR_SEAL.json",
                 OUT/"CPU_FORECAST_SEAL.json",CONF/"WALKER_TIMING_SEAL.json",
                 CONF/"NPU_PREDICTION_SEAL.json",OUT/"RTL_ROUTE_BINARY.json"):
        p=read(path)
        verify(p.get("input_pins",p.get("pins")))
    budget=read(LOCK)["budget"]
    capture=read(RAW/"P2/walker_119/qualification.json")
    assert capture["seed"]==119 and capture["exact_actions"]==32 and capture["three_way_bitwise"]
    cpu=read(OUT/"CPU_HOLDOUT_ADMISSION.json")
    cp=records(OUT/"CPU_REAL_HOLDOUT.csv")
    assert len(cp)==4 and {r["reference_cycles"] for r in cp}=={"39025"}
    assert not cpu["admitted"] and not cpu["rank_acceptance"]
    assert all(x["reference_delta"]==0 and x["corrected_delta"]==0 for x in cpu["pair_rank"])
    assert isclose(cpu["abs_error_pct_mean"],mean(abs(float(r["corrected_signed_pct"])) for r in cp))
    assert {r["macro_matches"] for r in cp}=={"52053"} and {r["store_uops"] for r in cp}=={"6469"}
    assert all(s["actual_max_physical_entries"]==2 for s in read(OUT/"CPU_RESIDUAL_DIAGNOSIS.json")["by_capacity"].values())
    npu=read(OUT/"NPU_SHARED_ADMISSION.json")
    npu_events=records(OUT/"NPU_SHARED_EVENTS.csv")
    assert npu["admitted"] and len(npu_events)==100
    for e in npu_events:
        for key in ("ready","start","complete","wait"):
            assert int(e["analytic_"+key])==int(e["rtl_"+key]),e
    payload=sum(int(e["bytes"]) for e in npu_events)
    assert payload==read(CONF/"NPU_PREDICTION_SEAL.json")["true_payload_B"]
    assert payload<=budget["npu"]["max_local_payload_B"]
    for name,case in npu["cases"].items():
        actual=[e for e in npu_events if e["case"]==name]
        assert len(actual)==case["events"] and case["pass"]
        assert sum(int(e["rtl_wait"]) for e in actual)==case["total_real_wait_cycles"]
        assert max(int(e["rtl_complete"]) for e in actual)==case["actual_span_cycles"]
    full=read(OUT/"WALKER119_COMPARISON.json")
    steps=records(OUT/"WALKER119_PER_STEP.csv")
    assert len(steps)==32*full["full_evaluations"]
    assert full["source_trajectory_sha256"]==sha(RUN/"workloads/tdmpc2_adarep/logical_ir.json")
    assert full["applied_guard"] and full["whole_target_absolute_status"]=="uncalibrated"
    assert full["CPU_actual_coverage_s"] is None and full["CPU_remains_common_under_serial_ATen"]
    assert full["physical_work"]["A"]["macs"]==full["physical_work"]["B"]["macs"]
    assert full["full_evaluations"]<=budget["window"]["event_evaluations_max"]
    for comp in full["rank"]:
        mode=comp["mode"]
        a,b=(full["wal"][h][mode]["npu_path_s"] for h in "AB")
        assert comp["B_lower"] and a>b and isclose(a-b,comp["A_minus_B_s"])
        for tag,loc in full["wal"].items():
            seq=[r for r in steps if r["mode"]==mode and r["candidate"]==tag]
            assert [int(r["step"]) for r in seq]==list(range(32))
            assert Counter(r["natural_path"] for r in seq)=={"replan":25,"reuse":7}
            assert isclose(sum(float(r["npu_path_s"]) for r in seq),loc[mode]["npu_path_s"])
    drams=records(RAW/"P3/WALKER119_STATEFUL_DDR.csv")
    new_lines=sum(int(r["lines"]) for r in drams)
    assert new_lines==full["consumed_DDR_requests_64B"]<=budget["window"]["stock_RAM_requests_64B_max"]
    for sig,item in full["new_stateful_stock_DDR"].items():
        actual=[r for r in drams if r["recipe"]==sig]
        assert len(actual)==2*item["blocks"] and sum(int(r["lines"]) for r in actual)==item["lines"]
        assert all(int(r["last_response"])>int(r["first_accept"]) for r in actual)
    caps=[
        ("gpu_",budget["gpu"]["starts_max"]),("o3_final_",budget["cpu"]["gem5_O3_starts_max"]),
        ("cpu_native_timing",budget["cpu"]["native_timed_jobs_max"]),
        ("rtl_shared_",budget["npu"]["RTL_simulation_starts_max"]),
        ("build_shared_rtl",budget["npu"]["RTL_builds_max"]),
        ("build_cpu_guest",budget["cpu"]["guest_builds_max"]),
        ("build_cpu_model",budget["cpu"]["model_builds_max"])]
    for prefix,cap in caps:
        assert_budget(prefix,cap)
    write(OUT/"EVIDENCE_AUDIT.json",{"result":"pass","checked_heldout_action_records":len(steps),
         "CPU_negative_gate_preserved":True,"NPU_exact_descriptor_count":len(npu_events),
         "fresh_stock_DDR_64B_requests":new_lines,"budget_checks":[
            {"prefix":prefix,"starts":len(started(prefix)),"limit":cap} for prefix,cap in caps],
         "scope":"Archived complete service/window checks. Target clock and PPA uncalibrated."})
    print("Checked sealed evidence, positive and negative admissions, and 192 held-out action timings.")

if __name__=="__main__":
    main()
