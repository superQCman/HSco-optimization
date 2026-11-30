"""Observed wall accounting for this exact five-candidate cold comparison."""
from ctx import *
from history import history,elapsed,ledger
P=RUNS/"20261129-wm-chiplet-cpu-fusion-efficiency"
def main():
    now=lambda k:elapsed(R,k)
    def source(run,k):return {"archive":run.name,"job":k,"wall_s":elapsed(run,k)}
    common={k:now(k) for k in ("freeze","capture_new","build_common","build_test")}
    common_s=sum(common.values())
    hist_primary=[source(P,"capture_dev"),source(P3,"capture_paired_01"),source(P3,"qualify_raw_capture"),
        source(P,"entry_diagnostic"),source(OLD,"diagnose_entry")]
    # entry_diagnostic includes the two 137 LayerNorm diagnostic pairs; do not bill them twice.
    hist_analytic=[source(OLD,"capture_106"),source(OLD,"job_cal_cal_mul_sq4"),source(OLD,"job_cal_cal_mul_sq32")]
    legacy=history();hc=sum(j["actual_wall_s"] for j in legacy)
    shared_development=sum(x["wall_s"] for x in hist_primary)+sum(now(k) for k in ("dev_lineage","build_dev","calibration","anchors"))
    fixed=common_s+shared_development
    structural=sum(now(k) for k in ("cold","build_memory","reuse","seal","entry_control"))
    ancestral=hc+sum(x["wall_s"] for x in hist_analytic)
    total=fixed+structural+ancestral;direct=common_s+now("direct")
    on=read(OUT/"BENCH_reuse.json");off=read(OUT/"BENCH_noreuse.json");small=read(OUT/"BASELINE_BENCH.json")
    sim=fixed+now("baselines")+now("seal")  # Conservative: charge independent CPU parity & hash sealing to comparisons as well.
    pure=common_s+elapsed(P,"capture_dev")+now("dev_lineage")+now("build_dev")+hc+elapsed(OLD,"capture_106")+now("cold")+now("build_memory")+on["template_two_lanes_s"]+on["layout_s"]+small["pure_projection_wall_s"]+now("seal")
    no_reuse=total-now("reuse")+now("noreuse")
    scripts=events(); old_research=sum(elapsed(P,k) for k in ("freeze","capture_new","build_common","build_test","direct"))
    study_costs={k:now(k) for k in ("noreuse","entry","baselines","trajectory","score")}
    scores=read(OUT/"SCORES.json")
    qok=scores["accuracy_pass"] and scores["direction_pass"] and scores["entry_pass"]
    jobs=list(map(json.loads,(RAW/"launches.jsonl").read_text().splitlines()));diag=list(map(json.loads,(RAW/"diagnostic_launches.jsonl").read_text().splitlines()))
    cal=[v for v in jobs if v["role"]=="cal"];di=[v for v in jobs if v["role"]=="direct"]
    assert len(cal)==7 and len(di)==5 and len(diag)==4
    counts={"gpu_starts":1,"calibration_gem5_processes":len(cal),"development_timed_intervals":sum(len(read(RAW/f"cal_sq{v['q']}/reference.json")["rows"]) for v in cal),
            "primary_gem5_processes":len(di),"primary_measured_intervals":220,"entry_gem5_processes":len(diag),"structural_sweeps":2,
            "zero_tick_decode_processes":sum(e["event"]=="start" and e["id"].startswith("zero_tick_") for e in scripts),
            "main_guests_linked":2,"template_guests_linked":2,"entry_guests_specialized":1,"model_builds":3,"rtl":0,"new_fitted_coefficients":0}
    b=LOCK["budget"]
    assert counts["zero_tick_decode_processes"]==2 and counts["structural_sweeps"]<=b["structural_sweeps_max"]
    colder=total+old_research
    from itertools import combinations
    durations={q:read(RAW/f"direct_sq{q}/verified.json")["gem5_process_s"] for q in LOCK["sq"]}
    total_process_s=sum(durations.values())
    split_choices=[(max(sum(durations[q] for q in subset),total_process_s-sum(durations[q] for q in subset)),subset)
        for count in range(1,len(durations)) for subset in combinations(durations,count)]
    best_sim_s,assignment=min(split_choices)
    data={"reference":"Same 44 sourced intervals, identical two warm / two timed repeats, same 5 capacities, one gem5 process per direct capacity, two fixed Intel CPU lanes, one production pass per method. Absolute target time uses 2GHz gem5; execution cost uses host wall.",
        "common_s":common,"new_dev_s":{k:now(k) for k in ("dev_lineage","build_dev","calibration","anchors")},"prior_shared_preparation_and_diagnostic_s":hist_primary,
        "prior_analytical_trace_and_entry_labels":hist_analytic,"original_training_jobs":legacy,"original_training_wall_upper_s":hc,
        "model_stages_s":{k:now(k) for k in ("cold","build_memory","reuse","seal","entry_control")},"direct_gem5_batch_s":now("direct"),"calibration_batch_s":now("calibration"),
        "routes_wall_s":{"fusion_including_all_trace_calibration_and_boundary_diagnostics":total,"direct_gem5":direct,"simulation_only":sim,"pure_analytical":pure,"fusion_without_reuse":no_reuse},
        "speedup":direct/total,"at_registered_quality":qok and direct/total>=10,"entry_and_accuracy_direction_pass":qok,
        "direct_schedule_sensitivity":{"measured_process_s":durations,"best_nonpreemptive_two_lane_estimate_s":common_s+best_sim_s,"ratio_if_individual_durations_unchanged":(common_s+best_sim_s)/total,"one_lane_assignment":assignment,"label":"Post hoc hypothetical assignment of measured job durations; primary speed uses the actual full batch stopwatch."},
        "additional_fusion_wall_over_equal_observation_rule_s":total-sim,"processing_reuse":{"on":on["wall_s"],"off":off["wall_s"],"factor":off["wall_s"]/on["wall_s"],"whole_route_factor":no_reuse/total,"identical_points":off["all_prediction_cells"]},
        "validation_costs_excluded_from_production_s":study_costs,"charge_current_validation_too_ratio":direct/(total+sum(study_costs.values())),
        "previous_full_validation_sweep_and_preparation_s":old_research,"if_old_validation_sweep_billed_entirely_to_one_new_window":{"fusion_wall_s":colder,"ratio":direct/colder,"type_rule_wall_s":sim+old_research,"type_rule_ratio":direct/(sim+old_research),"description":"Original blinded 137 benchmark later informed the choice of boundary tests. For an R&D-from-scratch single-window comparison, bill that entire old direct run and its preparation as well. Actual project R&D also includes engineering time, not measured."},
        "obs":{"blind_q":LOCK["blind_sq"],"host_cpus":b["host_cpus"],"gpu_kernel_busy_time_s":None,"training_comparison":"all scalar training-job durations charged conservatively in serial; no new fitted coefficients","cpu_frequency":"host scheduling/governor as observed; not controlled"},"budget_actual":counts}
    assert data["calibration_batch_s"]>=max(read(RAW/f"cal_sq{q}/verified.json")["gem5_process_s"] for q in LOCK["cal_sq"]+LOCK["ln_cal_extra"])
    save(OUT/"COSTS.json",data)
    print("full wall ratio",direct/total,"equal quality pass",data["at_registered_quality"])
if __name__=="__main__":main()

