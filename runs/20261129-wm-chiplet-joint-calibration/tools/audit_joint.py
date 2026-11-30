"""Audit primary evidence and per-stage conservation without rerunning experiments."""
import argparse
import csv
import math
from collections import Counter
from statistics import mean

from common import *
from score_ddr import load_rows

def rows(name):
    with (OUT/name).open(newline="") as f:
        return list(csv.DictReader(f))

def main():
    gate=read(CONF/"ROUND_GATE.json")["queue_budgets"]
    for file,key in (("manifest.start.json","pins"),("configs/STORAGE_REFERENCE_LOCK.json","input_sha256"),
                     ("configs/WINDOW_REFERENCE_SEAL.json","input_sha256")):
        verify_pins(read(RUN/file)[key])
    for file in ("rename.cc","iew.cc","lsq_unit.cc"):
        assert (G5SRC/"src/cpu/o3"/file).is_file()
    rename=(G5SRC/"src/cpu/o3/rename.cc").read_text()
    iew=(G5SRC/"src/cpu/o3/iew.cc").read_text()
    assert "freeEntries[tid].sqEntries -\n            (storesInProgress[tid] - fromIEW->iewInfo[tid].dispatchedToSQ)" in rename
    assert "freeEntries[tid].sqEntries = fromIEW->iewInfo[tid].freeSQEntries" in rename
    assert "toRename->iewInfo[tid].dispatchedToSQ++" in iew
    cpu=read(OUT/"CPU_SQ_FINAL.json")
    verdict=cpu["compared"]
    diagnostics=read(OUT/"CPU_SQ_FORENSICS.json")["profiles"]
    assert {c["sq"] for c in verdict}==set(gate["cpu"]["development_sizes"]+gate["cpu"]["holdout_sizes"])
    assert not cpu["heldout_admission"] and cpu["new_fitted_coefficients"]==0
    prior=read(OUT/"CPU_BASE_FORECAST.json")["forecast"]
    for case in verdict:
        k=str(case["sq"])
        obs=cpu["reference_profiles"][k]
        assert case["prior_cycles"]==prior[k]["predicted_cycles"]
        assert obs["output_matches"] and obs["body_macros"]==41579 and obs["body_stores"]==17914
        assert case["gem5_cycles"]==obs["cycles"] and case["candidate_cycles"] is None
        assert case["hot_write_response_cycles"]==2 and case["already_commit_backlogged_gap_cycles"]==0
    for capacity, diagnostic in diagnostics.items():
        obs=cpu["reference_profiles"][capacity]
        assert diagnostic["roi"]["cycles"]==obs["cycles"]
        assert sum(diagnostic["partition_ticks"].values())==obs["cycles"]*diagnostic["roi"]["ticks_per_cycle"]
        assert not diagnostic["probe_rows_at_cap"]
        assert diagnostic["roi_commit_sequence_counts"]["with_valid_paired_request"]==obs["body_stores"]
        assert diagnostic["sq_full_samples"]==obs["SQ_full_samples"]
        assert diagnostic["rename_SQFullEvents_reference"]==obs["SQFullEvents"]
    window=read(OUT/"JOINT_WINDOW_COMPARISON.json")
    neutral=read(OUT/"WINDOW_NEUTRAL_WORK.json")
    assert window["target_absolute_status"]=="uncalibrated"
    assert window["trace_sha256"]==neutral["trace_sha256"]==digest(LOGIC)
    assert window["step_branch"]==neutral["step_branch"]
    assert Counter(s["path"] for s in window["step_branch"])=={"replan":22,"reuse":10}
    held=read(OUT/"DDR_SERVICE_ADMISSION.json")
    lock=read(CONF/"STORAGE_REFERENCE_LOCK.json")
    hits=rows("WINDOW_LATENCY_BY_ACTION.csv")
    direct=rows("STORAGE_SELECTED_EVENTS.csv")
    raw_lines=0
    live_lines=0
    direct_scope={}
    for mapper in lock["mappers"]:
        raw=load_rows(mapper,lock["cases"])
        raw_lines+=sum(r["lines"] for group in raw.values() for r in group)
        seen={}
        for r in direct:
            if r["mapper"]!=mapper or r["stage"] not in {"dram_read","dram_write"}:
                continue
            key=r["recipe"],int(r["block"]),r["stage"]
            f,l,e=(int(r[f"direct_DRAM_{field}_cycle"]) for field in ("first_accept","last_accept","last_response"))
            completed=int(r["direct_DRAM_completed_lines"])
            assert f<=l<e and completed>0
            assert math.isclose(float(r["direct_service_ns"]),(e-f)*.682)
            assert key not in seen or seen[key]==(completed,f,l,e)
            seen[key]=(completed,f,l,e)
        direct_scope[mapper]={recipe:sum(v[0] for k,v in seen.items() if k[0]==recipe) for recipe in lock["direct_ops"]}
        assert direct_scope[mapper]==lock["direct_ops"]
        live_lines+=sum(v[0] for v in seen.values())
        npu={}
        for label in "AB":
            run=window["configurations"][mapper][label]
            archive=read(NPU/f"derived/replay_{label}/evaluation_result.json")
            assert run["mapping"]["effective_config_hash"]==archive["effective_config_hash"]
            assert run["mapping"]["hardware_hash"]==archive["hardware_hash"]
            source=archive["conditional_event_replay"]["traffic_and_work"]
            for have,want in (("npu_macs","npu_macs"),("npu_blocks","gemm_blocks"),
                              ("read_B","dma_read_payload_bytes"),("write_B","dma_write_payload_bytes")):
                assert run["work"][have]==source[want]
            assert run["admitted_DDR"]=={d:held["map_direction_scores"][mapper][d]["heldout_length"]["reference_admits_structural_service"]
                                      for d in ("read","write")}
            steps=[r for r in hits if r["mapper"]==mapper and r["hardware"]==label]
            assert [int(r["step"]) for r in steps]==list(range(32))
            assert [r["branch"] for r in steps]==[r["path"] for r in neutral["step_branch"]]
            npu[label]={}
            for mode in ("analytical","reference"):
                time=run[mode]["npu_total_ticks"]*1000/window["timebase_tick_Hz"]
                assert math.isclose(time,sum(float(r[f"{mode}_npu_ms"]) for r in steps))
                npu[label][mode]=time
        assert all(npu["A"][m]>npu["B"][m] for m in ("analytical","reference"))
        for mode in ("analytical","reference"):
            assert math.isclose(npu["A"][mode]-npu["B"][mode],
                                window["rank"][mapper][mode]["A_minus_B_ms"])
    assert raw_lines+live_lines==window["measured_backend_64B_requests"]==lock["all_planned_reference_lines"]
    assert window["full_evaluations"]==gate["storage_and_reference"]["cap_full_window_evaluations"]
    assert raw_lines+live_lines<=gate["storage_and_reference"]["cap_independent_reference_transactions"]
    assert len(starts("o3_joint"))<=gate["cpu"]["o3_starts_max"]
    assert len(starts("build"))==gate["backend"]["build_attempts_max"]+1  # Three DDR builds and one SQ observer.
    report={"result":"pass","source_pins":"checked",
      "CPU":{"gem5_source_sha256":pins([
          G5SRC/f"src/cpu/o3/{f}" for f in ("rename.cc","iew.cc","lsq_unit.cc")]),
          "exact_macro_uop_output_and_cpu_clock":True,"claude_partition_conserved":True,
          "heldout_CAPACITY_count":2,"heldout_MAPE_pct":mean(abs(x["prior_signed_pct"]) for x in verdict if x["group"]=="heldout_capacity")},
      "NPU":{"stable_ordering_for_maps":list(lock["mappers"]),"per_action_rows_checked":len(hits),
          "continuous_reference_completed_lines":live_lines,"isolated_and_pair_completed_lines":raw_lines,
          "direct_complete_recipe_lines":direct_scope,"full_evaluations":window["full_evaluations"]},
       "scope":"Archive integrity and component timing interactions. Does not establish target absolute latency, generalization, quality or PPA."}
    path=OUT/"JOINT_EVIDENCE_AUDIT.json"
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="recompute and compare without writing")
    if parser.parse_args().check:
        assert read(path)==report,"audit record differs from archived evidence"
    else:
        write(path,report)
    print("Verified frozen identity, CPU packet/interval conservation, DDR accepted/completed requests, and 32-step A/B accounting")
    print("Heldout CPU MAPE",report["CPU"]["heldout_MAPE_pct"],"DDR accepted/completed",raw_lines+live_lines)

if __name__=="__main__":
    main()

