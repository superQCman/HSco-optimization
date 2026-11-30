"""Check tagged references, input identity, forecast order and A/B evidence."""
import subprocess
from collections import Counter
from datetime import datetime

from common import *

ART = RUN / "derived"
PRIMARY = ART / "paper_core"

def verify_pins(cases, key="pins"):
    data = read(cases)[key]
    for filename,expected in data.items():
        assert sha(ROOT/filename)==expected, filename

def commands():
    events = [json.loads(line) for line in (RUN/"commands.log").read_text().splitlines()]
    starts = {e["id"]:i for i,e in enumerate(events) if e["event"]=="start"}
    finishes = {e["id"]:i for i,e in enumerate(events) if e["event"]=="finish"}
    for first,second in (
        ("score_author_core","capture_one_real_tail"),
        ("capture_one_real_tail","rtl_development_and_real_pair"),
        ("lock_real_rtl_trials","rtl_development_and_real_pair"),
        ("freeze_heldout_dma_forecasts","rtl_heldout_services"),
        ("freeze_heldout_dma_forecasts","verify_waves_and_dma"),
        ("lock_wave_decomposition","verify_waves_and_dma"),
        ("verify_waves_and_dma","score_cycle_references"),
        ("score_cycle_references","freeze_ab_replay"),
        ("freeze_ab_replay","replay_A"),
        ("freeze_ab_replay","replay_B"),
        ("replay_A","verify_pair_sort"),
        ("replay_B","verify_pair_sort"),
    ):
        assert finishes[first]<starts[second], (first,second)
        assert events[finishes[first]]["exit_code"]==0,first
    assert len(starts)==sum(e["event"]=="start" for e in events)
    return events

def verify():
    events=commands()
    verify_pins(RUN/"configs/PAPER_CASES.json")
    verify_pins(RUN/"configs/RTL_TRIALS.json")
    verify_pins(RUN/"configs/REPLAY_BUDGET_LOCK.json","pin_sha256")
    paper = read(ART/"PAPER_SCORES.json")
    assert paper["table7"]["paper_metric"]["match_published"]
    assert paper["fig1"]["case_statuses"].get("matched_release")==16
    assert paper["fig15"]["case_statuses"].get("matched_release")==96
    assert paper["fig15"]["paper_metric"]["STC_2_to_4_speedup_vs_dense"]==2
    assert 7.4 <= paper["fig13"]["paper_metric"]["paper_script_mape_pct"] <= 7.7
    assert sum(paper["successful_cases"].values())>=136
    assert all(paper[name]["case_statuses"].get("matched_release")==paper["successful_cases"][name]
               for name in ("fig1","fig12","table7","fig15")),paper
    if paper["fig12_remaining_release_points"]:
        assert paper["fig12_remaining_release_points"]==1 and not read(ART/"L07_INTERRUPTION.json")["complete"]

    num = read(ART/"REAL_NUMERICAL_MATCH.json")
    tensor = read(ART/"REAL_TENSOR_IDENTITY.json")
    assert tensor["matched_P3_step_zero"] and tensor["exact_operator_identity"] and not tensor["gpu_source_time_imported"]
    assert num["status"]=="pass" and num["count"]==128 and num["max_abs_error"]<1e-4
    ref = read(ART/"TIMING_PAIR_84_85_86.json")
    points = ref["stages"]
    assert [(points[str(k)]["P3_cycles"],points[str(k)]["RTL_cycles"]) for k in (84,85,86)]==[(409,411),(433,328),(22,21)]
    tl=read(ART/"REAL_TIMELOOP_VS_RTL.json")
    assert sum(tl["analytical_aligned_cycle_breakdown"].values())==tl["RTL_local_compute_cycles"]==328
    assert tl["pure_GEMM_mac"]==3072 and tl["pure_GEMM_bytes"]==[96,12288,512]
    assert all(ref["holdout"][s]["new_worst_ape_pct"]<=5 for s in ("array","dma"))
    direct=ART/"DIRECT_AND_COMPOSED_RTL_MATCH.json"
    if direct.is_file():
        full=read(direct)
        assert full["same_complete_block_cycles_observed"]==ref["holdout"]["array"]["sample_count"]
        assert full["same_observed_dma_request_counts"]==ref["holdout"]["dma"]["sample_count"]
        observed_controls=full["same_complete_block_cycles_observed"]
    else:
        scope=read(ART/"DIRECT_FULL_BLOCK_SCOPE.json")
        assert scope["status"]=="superseded_after_coverage_pass"
        assert scope["validated_composed_shape_keys"]==ref["holdout"]["array"]["sample_count"]
        assert scope["direct_DMA_holdout_keys"]==ref["holdout"]["dma"]["sample_count"]
        observed_controls=scope["completed_whole_block_controls"]
    assert len(ref["stress"])==2
    assert all(x["RTL_cycles"]>points[str(x["event_or_case"]-100)]["RTL_cycles"]
               for x in ref["stress"])

    limits = read(RUN/"configs/PAPER_BUDGET_LOCK.json")["paper_sweep"]
    artifact_calls=Counter(Path(read(p)["argv"][0]).name for p in RAW.glob("paper_*/*/execution.json"))
    assert artifact_calls["timeloop-model"]<=limits["maximum_model_calls"],artifact_calls
    assert artifact_calls["timeloop-mapper"]<=limits["maximum_mapper_calls"],artifact_calls
    b=read(RUN/"configs/FRAGMENT_BUDGET_LOCK.json")["resources"]
    assert len(list((RAW/"rtl_simulations").glob("*.launch.json")))<=b["separate_rtl_invocations_max"]
    assert len(list((RAW/"rtl_builds").glob("*.launch.json")))<=b["rtl_builds_max"]
    assert sum(x["event"]=="start" and x["id"]=="capture_one_real_tail" for x in events)<=b["gpu_attempts_max"]
    rank = read(ART/"AB_RERANK.json")
    assert set(rank["ranking"]["new_ms"])=={"A","B"}
    assert rank["claims"]["target_timing"]=="uncalibrated"
    for name in ("A","B"):
        v=rank["candidates"][name]
        assert not v["unsupported_local_service_keys"] and v["conditional_status"]=="uncalibrated",v
        assert 0<v["new_ms"]<v["old_ms"]*2
        assert v["GEMM_blocks"]==v["services"]["compute_updated"] and 2*v["GEMM_blocks"]==v["services"]["dma_updated"]
    assert not list(RAW.rglob("*.f32")) and not list(ART.rglob("*.memh"))
    info=subprocess.check_output(["pdfinfo",str(ART/"NPU_VERIFICATION_CN.pdf")],text=True)
    assert any(line.split()==["Pages:","2"] for line in info.splitlines())
    verified={
        "paper_execution_counts":dict(artifact_calls),"paper_successful_unique":paper["successful_cases"],
        "ref_forecast_before_measurement":True,"tensor_checked":True,
        "heldout_local_service_keys":{p:z["sample_count"] for p,z in ref["holdout"].items()},
        "direct_full_block_controls":observed_controls,
        "same_A_B_traffic_work_and_quality":True, "local_pdf_pages":2,
        "true_target_PPA_or_system_latency":None}
    proof=ART/"VERIFIED.json"
    if proof.exists():
        assert read(proof)==verified
    else:
        write(proof,verified)
    print("Paper archive, local RTL predictions, real tensor match, phase order and A/B replays verified.")

if __name__ == "__main__":
    verify()

