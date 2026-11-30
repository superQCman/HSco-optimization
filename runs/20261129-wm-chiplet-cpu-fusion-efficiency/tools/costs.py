"""Account for matched two-lane route wall time, including source templates and calibration ancestry."""
from ctx import *
def ledger(directory):
    with (directory/"cost_ledger.csv").open() as f:return {r["id"]:r for r in csv.DictReader(f)}
def elapsed(archive,key):
    r=ledger(archive)[key];assert int(r["exit_code"])==0
    return float(r["wall_time_s"])
def history():
    base=RUNS/"20261128-wm-chiplet-p4-concorde-integrated-transfer";grid=RUNS/"20261128-wm-chiplet-p4-concorde-hpcg-independent-grid"
    lq=RUNS/"20261127-wm-chiplet-p4-concorde-lq-study";ob=RUNS/"20261128-wm-chiplet-p4-concorde-hpcg-onboarding"
    keys=read(base/"derived/calibration.json")["training_keys"];samples=read(grid/"derived/training_hpcg_labels.json")
    jobs=[]
    def charge(ar,k,why):jobs.append({"archive":ar.name,"job":k,"actual_wall_s":elapsed(ar,k),"why":why})
    for k in keys:
        row=samples[k];archive=(grid if "job" in row else lq)
        charge(archive,row.get("job") or row["archive_case"],k)
    assert len(jobs)==32 and len({(z["job"],z["archive"]) for z in jobs})==32
    # Conservative serial charge; overlapping independent jobs or preparation for other programs
    # only increase this upper bound on the cost of producing the three pre-existing coefficients.
    for ar,jobs_to_add in ((lq,("hpcg_official_source","verify_hpcg_source","extract_hpcg_reference","build_guests","capture_new_guests")),
              (ob,("capture_both_hpcg_layouts","normalize_independent_hpcg_traces")),
              (base,("capture_serial_inputs","qualify_all_functional_inputs","assemble_fit_seal","check_resident_hit_latency"))):
        for k in jobs_to_add:charge(ar,k,"one-time development preparation/feature assembly/fit, conservatively charged")
    return jobs
def main():
    l=ledger(R);wall=lambda k:elapsed(R,k); h=history()
    shared={"target_capture_and_independent_replay":wall("capture_new"),"shared_compile":wall("build_common"),"target_link_and_output_check":wall("build_test")}
    shared_s=sum(shared.values());cal={"development_capture":wall("capture_dev"),"development_link_and_check":wall("build_dev"),"isolated_development_gem5_pair":wall("clean_cal")}
    # The individual build times overlap in the preparatory run. Charging their serial sum
    # conservatively avoids understating fusion costs. Fresh clean_cal is the non-overlapped repeat.
    anchors=sum(cal.values());ben=read(OUT/"BENCH_reuse.json");off=read(OUT/"BENCH_noreuse.json")
    pred={"original_dev_template_capture":elapsed(OLD,"capture_106"),"fresh_template_rebuild_and_compile":wall("cold_rebuild"),
        "memory_replay_build_and_pattern_extraction":wall("build_memory"),"template_solve_cache_replay_projection":ben["wall_s"],
        "seal_and_hash_check":wall("seal")}
    ancestry=sum(j["actual_wall_s"] for j in h);private=sum(pred.values())
    direct=shared_s+wall("direct");fusion=shared_s+anchors+private
    primary=fusion+ancestry;sim=shared_s+anchors+ben["sim_only_projection_s"]+wall("seal")
    # Pre-run smoke/preparations that were replaced by clean measured runs are still research costs.
    preliminary=sum(wall(k) for k in ("calibration","reuse_ln","reuse_mul","analyze_layout"))
    jobs=[json.loads(z) for z in (RAW/"launches.jsonl").read_text().splitlines()]
    starts={k:sum(z["role"]==k for z in jobs) for k in ("cal","direct","clean_cal")}
    probes=list(map(json.loads,(RAW/"diagnostic_launches.jsonl").read_text().splitlines()))
    diag=len(probes)
    sources=read(OUT/"SCORES.json");ratio=direct/primary
    req=sources["accuracy_pass"] and sources["direction_pass"]
    extra=wall("bench_noreuse")+wall("entry_diagnostic")+preliminary+float(l["gpu_check"]["wall_time_s"])
    pure=shared_s+cal["development_capture"]+cal["development_link_and_check"]+private
    methods={"direct_gem5":direct,"fusion_with_original_parameter_development_upper_s":primary,
        "fusion_on_precalibrated_core":fusion,"fusion_without_reuse_with_ancestry":primary-ben["wall_s"]+off["wall_s"],
        "simulation_only":sim,"pure_on_precalibrated_core":pure,
        "pure_with_original_parameter_development_upper_s":pure+ancestry}
    res={"common_measured_wall_s":shared,"development_wall_s":cal,"analytical_wall_s":pred,
       "one_time_preexisting_coefficients":{"sources":h,"conservative_serial_wall_s":ancestry,
          "unit_response_of_each_legacy_coefficient":ben["three_legacy_coefficient_sensitivities"]},
       "host_cpus":LOCK["budget"]["host_cpus"],"direct_batch_wall_s":wall("direct"),"clean_cal_batch_wall_s":wall("clean_cal"),
       "routes_wall_s":methods,"wall_ratio_conservative":ratio,"wall_ratio_precalibrated":direct/fusion,"unqualified_10x":ratio>=10,
       "quality_plus_10x":ratio>=10 and req,"full_admission":ratio>=10 and req and sources["entry_pass"] and sources["analytical_contribution"]["pass"],
       "reuse_ablation":{"on_s":ben["wall_s"],"off_s":off["wall_s"],"factor":off["wall_s"]/ben["wall_s"],
          "end_to_end_factor":methods["fusion_without_reuse_with_ancestry"]/primary,"identical_cells":off["identical_cells"]},
       "research_costs_excluded_from_deployable_route":{"preliminary_replaced_by_clean_local_runs_s":preliminary,
           "startup_and_postscore_diagnostic_batch_s":wall("entry_diagnostic"),
           "short_ln_postscore_within_batch_s":float(l["capacity_diagnosis"]["wall_time_s"]),
           "full_ln_postscore_within_batch_s":float(l["stream_diagnosis"]["wall_time_s"]),"no_reuse_measurement_s":wall("bench_noreuse"),
           "failed_GPU_visibility_probe_s":float(l["gpu_check"]["wall_time_s"]),
           "charge_preliminary_and_failure_sensitivity_ratio":direct/(primary+preliminary+float(l["gpu_check"]["wall_time_s"])),
           "charge_all_auxiliary_sensitivity_ratio":direct/(primary+extra)},
       "actual_starts":{"development_gem5":starts["cal"]+starts["clean_cal"],"primary_gem5":starts["direct"],"diagnostic_gem5":diag,
             "entry_gem5":sum("placement" in v for v in probes),"short_ln_gem5":sum(v.get("role")=="short_ln_failure" for v in probes),
             "full_ln_gem5":sum(v.get("role")=="full_ln_failure" for v in probes),
             "offline_decode_zero_ticks":sum(k.startswith("zero_tick_") for k in l),"gpu_containers":sum(k in l for k in ("capture_new","capture_dev")),
             "guest_images_built_or_specialized":5,"model_builds":3,"structural_passes":3,"gpu_device_active_time":"not_measured","rtl":0,"new_fitted_coefficients":0},
       "protocol":"Per-stage measured active wall. Within each parallel gem5 batch use actual outer duration. Serial charge of independent preparations is a conservative fusion cost. Both routes start with the installed local gem5/toolchain. Original training is charged as separately traceable observed wall on its originating host schedule. First trial had short overlap of extra model work with two calibration jobs on the same two lanes; only isolated repeat used for route timing."}
    assert starts["direct"]<=LOCK["budget"]["primary_direct_starts_max"] and starts["cal"]+starts["clean_cal"]<=LOCK["budget"]["calibration_o3_starts_max"] and diag<=LOCK["budget"]["extra_diagnostic_o3_starts_max"]
    path=OUT/"COSTS.json"
    if "--review" in sys.argv:
        previous=read(path)
        assert {k:v for k,v in previous.items() if k!="actual_starts"}=={k:v for k,v in res.items() if k!="actual_starts"}
        assert previous["actual_starts"]["entry_gem5"]==diag==sum(res["actual_starts"][k] for k in ("entry_gem5","short_ln_gem5","full_ln_gem5"))
        tmp=path.with_suffix(".json.review");save(tmp,res);tmp.replace(path)
    else:save(path,res)
    print("raw conservative ratio",ratio,"at qualifying accuracy and ranking",res["quality_plus_10x"])
if __name__=="__main__":main()
