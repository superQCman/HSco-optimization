"""Cold production costs and separately identified one-window discovery sensitivity."""
from itertools import combinations
from ctx import *
from history import history,elapsed
PREV=RUNS/"20261129-wm-chiplet-cpu-fusion-queue-boundary"
EARLY=RUNS/"20261129-wm-chiplet-cpu-fusion-efficiency"
def main():
    t=lambda name:elapsed(R,name)
    common={k:t(k) for k in ("freeze","capture_new","build_common","build_test")}
    dev={k:t(k) for k in ("capture_dev","build_dev","factorial_guests","factorial_cal","calibration")}
    # These prior diagnostic acquisitions informed development and should not disappear from the production accounting.
    shared_prior=[(P3,"capture_paired_01"),(P3,"qualify_raw_capture"),(EARLY,"entry_diagnostic"),(OLD,"diagnose_entry")]
    analysis_prior=[(OLD,"capture_106"),(OLD,"job_cal_cal_mul_sq4"),(OLD,"job_cal_cal_mul_sq32")]
    def record(a):return {f"{run.name}/{k}":elapsed(run,k) for run,k in a}
    prior=record(shared_prior);struct_prior=record(analysis_prior)
    historical=history();training=sum(r["actual_wall_s"] for r in historical)
    fixed=sum(common.values())+sum(dev.values())+sum(prior.values())
    structural={k:t(k) for k in ("cold_rebuild","build_layout","reuse","entry_control")}
    fusion=fixed+sum(structural.values())+sum(struct_prior.values())+training+t("seal")
    pause_path=R/"environment/PAUSE_RECEIPT.json"
    pause_s=0.
    if pause_path.exists():
        resume=read(R/"environment/RESUME_RECEIPT.json");park=read(pause_path)
        pause_s=(resume["monotonic_ns"]-park["monotonic_ns"])/1e9
        assert pause_s==resume["pause_s"] and pause_s>=0
    direct_active=t("direct")-pause_s
    assert direct_active>0
    direct=sum(common.values())+direct_active
    simple=fixed+t("baselines")+t("seal")
    off=fusion-t("reuse")+t("noreuse")
    bench=read(OUT/"BENCH_reuse.json"); no=read(OUT/"BENCH_noreuse.json")
    assert no["all_prediction_cells"]==bench["all_prediction_cells"]==396
    streams=[json.loads(l) for l in (RAW/"launches.jsonl").read_text().splitlines()]
    jobs=[json.loads(l) for l in (RAW/"row_launches.jsonl").read_text().splitlines()]
    diag=[json.loads(l) for l in (RAW/"diagnostic_launches.jsonl").read_text().splitlines()]
    D=[v for v in streams if v["role"]=="direct"];C=[v for v in streams if v["role"]=="cal"]
    b=LOCK["budget"]
    counted={"gpu_starts":len([e for e in events() if e["event"]=="start" and e["id"] in ("capture_dev","capture_new")]),
       "dev_stream_o3":len(C),"dev_stream_ROI_labels":sum(len(read(RAW/f"cal_sq{z['q']}/reference.json")["rows"]) for z in C),"dev_factor_o3":len(jobs),"dev_factor_ROI_labels":len(jobs),
       "target_o3":len(D),"target_ROI_labels":sum(len(read(RAW/f"direct_sq{z['q']}/reference.json")["rows"]) for z in D),"entry_o3":len(diag),"model_builds":3,"guest_builds_or_specializations":9,"structural_sweeps":2,"zero_tick_decodes":sum(e["event"]=="start" and e["id"].startswith("zero_tick") for e in events()),"new_coefficients":0,"rtl_starts":0}
    ratios=[(counted[k],b[key]) for k,key in (("gpu_starts","gpu_starts_max"),("dev_stream_o3","dev_stream_o3_starts_max"),("dev_factor_o3","dev_row_o3_starts_max"),("target_o3","primary_direct_starts_max"),("entry_o3","extra_diagnostic_o3_starts_max"),("model_builds","model_builds_max"),("guest_builds_or_specializations","guest_builds_or_specializations_max"),("structural_sweeps","sq_structural_sweeps_max"),("zero_tick_decodes","zero_tick_decodes_max"))]
    assert all(v<=cap for v,cap in ratios) and (len(C),len(jobs),len(D),len(diag))==(8,44,6,4)
    assert counted["dev_stream_ROI_labels"]==28 and counted["target_ROI_labels"]==396
    scores=read(OUT/"SCORES.json")
    valid=scores["accuracy_pass"] and scores["direction_pass"] and scores["entry_pass"]
    hist_sweeps={ar.name:{k:elapsed(ar,k) for k in ("freeze","capture_new","build_common","build_test","direct")} for ar in (EARLY,PREV)}
    # Both previous campaigns contributed to choices. Sensitivity additionally includes their dev/analysis/diagnosis,
    # taking only nonnested recorded top-level jobs and subtracting costs included in this production route.
    from history import ledger
    def older_jobs(ar):
        bills={}
        for k,recorded in ledger(ar).items():
            if (ar==EARLY and k in ("capacity_diagnosis","stream_diagnosis")) or k.startswith("zero_tick_") or (ar,k) in shared_prior or (ar,k) in analysis_prior:continue
            bills[k]=float(recorded["wall_time_s"])
        return bills
    prior_full={a.name:older_jobs(a) for a in (EARLY,PREV)}
    research=sum(sum(a.values()) for a in prior_full.values())
    individual={q:read(RAW/f"direct_sq{q}/verified.json")["gem5_process_s"] for q in LOCK["sq"]}
    if pause_s:
        for z in park["jobs"]:
            if z["role"].startswith("direct_sq"):individual[int(z["role"].split("sq")[1])]-=pause_s
    best=min(max(sum(individual[q] for q in choose),sum(individual.values())-sum(individual[q] for q in choose)) for choose in combinations(LOCK["sq"],3))
    # A single direct application needs no development data. This deliberately favors its denominator.
    result={"common_s":common,"dev_s":dev,"historical_shared_s":prior,"historical_structure_s":struct_prior,"original_training_jobs":historical,"training_s":training,
        "production_model_s":structural,"seal_s":t("seal"),"direct_batch_s":direct_active,"wall_including_user_pause_s":t("direct"),"personal_pause_excluded_s":pause_s,"routes_s":{"fused_cold":fusion,"direct":direct,"sim_only":simple,"fused_no_reuse":off},
        "raw_speedup":direct/fusion,"at_quality_speed_pass":valid and direct/fusion>=10,"quality_pass":valid,"simple_meets_primary_quality":scores["all_sim_only_meeting_primary_quality"],
        "added_fusion_vs_simple_s":fusion-simple,"processing_s":{"reuse":bench["wall_s"],"rebuild_each_q":no["wall_s"],"factor":no["wall_s"]/bench["wall_s"],"identical":396},
        "comparison":{"host_cpus":b["host_cpus"],"parallel_lanes":2,"direct_schedule_measured_process_s":individual,"balanced_three_each_ideal_s_if_costs_fixed":best+sum(common.values()),"absolute_model_clock_hz":2000000000,"host_policy":"Same designated CPU lanes and deterministic scenario; no host frequency lock."},
        "budget_actual":counted,"two_previous_validation_and_prep_s":hist_sweeps,"previous_full_top_level_costs_for_RD_s":prior_full,"previous_R_D_s":research,
        "including_both_previous_campaigns_ratio":direct/(fusion+research),"holdout_validation_overhead_s":{k:t(k) for k in ("noreuse","entry","score")},
        "limits":"Route times sum measured nonoverlapping cold stages and charge historical setup and all 32 fit observations; test-only probes, plots and evaluation are audit costs. Production comparison does not amortize calibration across consumers. Previous R&D sensitivity conservatively adds nonnested recorded stages of both earlier campaigns, including failed calls, before any engineering labor; independent tasks are charged serially."}
    save(OUT/"COSTS.json",result)
if __name__=="__main__":main()

