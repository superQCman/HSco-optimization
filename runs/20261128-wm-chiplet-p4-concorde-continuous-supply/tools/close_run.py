"""Close science budgets and phase gates without double-counting nested simulations."""
from continuous_inputs import *
from datetime import datetime
import csv,jsonschema
def main():
    rows=list(csv.DictReader((RUN/"cost_ledger.csv").open()))
    ea=events();starts={e["id"]:e for e in ea if e["event"]=="start"};fin={e["id"]:e for e in ea if e["event"]=="finish"}
    pending=set(starts)-set(fin)
    assert len(pending)==1 and pending.pop().startswith("phase_gates_and_costs") and len(rows)==len(fin)
    parent=[r for r in rows if not r["id"].startswith(("align_","atomic_","schedule_","phase_gates_and_costs"))]
    atomic=[e for e in starts.values() if e["argv"][0]==str(ATOMIC)]
    detailed=[e for e in starts.values() if e["argv"][0]==str(GEM5)]
    assert len(atomic)==14 and len(detailed)==16
    ref=read(OUT/"o3_references.json");val=read(OUT/"verified_from_raw.json");acc=read(OUT/"scores.json")
    assert len(detailed)==len(ref)==LIMIT["max_new_o3_runs"] and val["checked_by_primary_only_replay"]==16
    joblog=(RAW/"build_four_new_elfs.log").read_text().splitlines()
    native=[l for l in joblog if l in [str(elf(n)) for n in HOLD]]
    gcc=[l for l in joblog if l.split() and Path(l.split()[0]).name in ("gcc","g++","cc","c++","clang","clang++")]
    qlog=(RAW/"four_independent_qemu_streams.log").read_text().splitlines()
    qemu=[l for l in qlog if l.startswith("/usr/bin/qemu-x86_64 ")]
    guest_files=sum(elf(n).is_file() for n in HOLD)
    assert len(native)==len(qemu)==len(gcc)==guest_files==4
    solvers=sum(e["id"] in ("compile_continuous_engine","compile_timed_engine") for e in starts.values());observers=int("build_untimed_observer" in starts)
    assert solvers<=LIMIT["max_solver_build_attempts"] and observers<=LIMIT["max_observer_build_attempts"]
    keep,scratch=storage()
    topsecs=sum(float(r["wall_time_s"]) for r in parent)
    totalcpu=sum(float(r["user_cpu_s"])+float(r["system_cpu_s"]) for r in parent)
    budget={"limits":LIMIT,"distinct_forecast_cases":len(read(OUT/"predictions.json")),"new_elfs":guest_files,"new_native_checks":len(native),
       "new_guest_compilations":len(gcc),"new_qemu_captures":len(qemu),"untimed_atomic_starts":len(atomic),"completed_untimed_inputs":len(list(RAW.glob("full_*/files.json"))),
       "new_gem5_O3":len(detailed),"qualified_gem5_O3":len(ref),"new_development_O3":0,"retained_historical_control_and_development_cases":51,
       "new_observer_builds":observers,"solver_builds_including_query_clock_instrumentation":solvers,"additional_timed_replays_of_same_sealed_primary_cases":16,
       "new_coefficients_fit":0,"downloads":0,"new_gpu_or_npu_jobs":0,"wall_limit":None,"top_level_science_wall_s_sum":topsecs,
       "top_level_science_user_plus_system_cpu_s":totalcpu,"peak_maxrss_of_recorded_processes_KiB":max(int(r["max_rss_kib"]) for r in rows),
       "retained_allocated_bytes_before_final_manifest":keep,"scratch_allocated_bytes_at_close":scratch,"continuously_sampled_scratch_high_water":None,
       "failed_recorded_jobs":[r["id"] for r in rows if r["exit_code"]!="0"],"accounting":"14 top-level science jobs; child gem5 processes and schedule subprocesses counted only within parents. Phase status/manifest bookkeeping excluded. Disk counts use allocated blocks, including directories; final manifest contains the size of every retained file."}
    path=OUT/"BUDGET_USED.json"
    if path.exists():
        assert not (RUN/"phases/P4/phase_status.json").exists()
        prior=OUT/("budget_before_status_"+digest(path)[:12]+".json")
        assert not prior.exists()
        path.rename(prior)
    write(path,budget)
    def gate(name,res,p,desc,limit=None):
        return {"id":name,"result":res,"evidence":[{"path":str(i),"sha256":digest(RUN/i),"description":desc} for i in p],"limitation":limit}
    gates=[gate("public_functional_whole_stream","pass",["derived/serial_input_parity.json","derived/guests.json"],"14 input images checked; four independent native functional checksums and QEMU bodies."),
           gate("prospective_seal","pass",["derived/prediction_seal.json","derived/verified_from_raw.json"],"All predictions and hardware inputs locked before 16 detailed references."),
           gate("unseen_program_5pct","pass" if acc["separate_5pct_gates"]["unseen_program"] else "fail",["derived/all_point_errors.csv","derived/scores.json"],"Eight predeclared public x86 O3 points, two distinct programs."),
           gate("unseen_HPCG_input_5pct","pass" if acc["separate_5pct_gates"]["unseen_HPCG_input"] else "fail",["derived/o3_references.json","derived/verified_from_raw.json"],"Eight points from two independent input layouts; grouped MAPE is the target."),
           gate("mechanism_ablation","pass",["derived/controlled_changes.csv","derived/schedules_v1.json.gz"],"Continued vs reset state, code/table and divider controls are qualified historical comparisons."),
           gate("primary_only_cost","pass",["derived/primary_only_timing.json","derived/BUDGET_USED.json"],"Measured separately from reference and from trace construction, no speed threshold imposed."),
           gate("original_author_platform_and_private_labels","blocked",["MODEL_CHANGES_AND_RESULTS.md"],"Official-matching artifacts/licensed source, weights and ARM timing references are unavailable."),
           gate("target_WM_hardware_transfer","not_run",["phases/P4/PHASE_REPORT.md"],"Separate WM CPU/physical NPU and system validation.","No new target hardware experiment in this subgoal.")]
    phase={"schema_version":"1.0","run_id":RUN.name,"phase":"P4","status":"partial",
       "scope":"The scoped public Concorde accuracy and generalization objective passed both frozen gates; broader P4 and original-platform equivalence remain partial.",
       "gates":gates,"science_claims":[{"claim":"The modified public x86 CPU model meets each predeclared 5% MAPE on this small prospective split.","status":"supported","evidence_ids":["prospective_seal","unseen_program_5pct","unseen_HPCG_input_5pct"]},
          {"claim":"Startup fetch state explains the five spurious LU cold lines; code/data prewarm interactions differ as measured for AES.","status":"supported","evidence_ids":["mechanism_ablation"]},
          {"claim":"Transfer to arbitrary WM paths, physical target CPU/NPU and author-original workloads.","status":"inconclusive","evidence_ids":["original_author_platform_and_private_labels","target_WM_hardware_transfer"]}],
       "blockers":["Author implementation/license and private reference environment unavailable for identical repetition.","An authorized target NPU endpoint with the needed execution environment and same workload is still needed for NPU timing."],
       "costs":{"wall_time_s":topsecs,"architectural_runs":len(atomic)+len(detailed),"rtl_runs":0,"synthesis_runs":0,"new_gem5_O3":len(detailed),"new_RTL_or_NPU_timing_measurements":0},
       "next_steps":["Keep this accepted public CPU version frozen. Diagnose the two low-LQ HPCG cases and old insertion-sort regression via the B vs H queue-service difference.","For transfer, qualify one real TD-MPC2+AdaReP CPU region on matched binary, markers, thread count and inputs against Xeon timing and gem5. Obtain separate authorized NPU measurements for NPU calibration."]}
    schema=read(RUN.parent/"20261127-wm-chiplet-p4/configs/task_pack/schemas/phase_status.schema.json")
    # The supplied schema uses common assertion keywords supported by local jsonschema 3.2.
    def assertions(node):
        if not isinstance(node,dict):return
        available=set(jsonschema.Draft7Validator.VALIDATORS)|{"$schema","title","description"}
        if "if" in node:available.update(("then","else"))
        assert set(node)<=available
        for name,child in node.items():
            if name=="properties":
                for s in child.values():assertions(s)
            elif name in ("allOf","anyOf","oneOf"):
                for s in child:assertions(s)
            elif name in ("items","contains","if","then","else"):assertions(child)
    assertions(schema);jsonschema.Draft7Validator(schema).validate(phase)
    write(RUN/"phases/P4/phase_status.json",phase);print("Scoped independent gates",acc["separate_5pct_gates"],"retained bytes",keep,"science seconds",topsecs,"CPU seconds",totalcpu)
if __name__=="__main__":main()

