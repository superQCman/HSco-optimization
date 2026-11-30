"""Account for bounded experiments, independently recheck scored labels, and pin the final delivery."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from math import ceil, isclose
from statistics import mean
from urllib.parse import unquote
import re
import jsonschema
from paths import *

phase=RUN/"phases/P4"
def costs():
    events=ledger()
    start={v["id"]:v for v in events if v["event"]=="start"}
    by={}
    with (RUN/"cost_ledger.csv").open() as f:
        for row in csv.DictReader(f):
            name=row["id"]
            if name.startswith("job_"): group=name.split("_")[1]
            elif name.startswith("capture_"): group="capture_GPU"
            elif name.startswith("zero_tick_"): group="nested_decoder"
            else: group=name
            by.setdefault(group,[]).append((start[name],row))
    groups={}
    for key,records in by.items():
        spans=[]; cpu=0; rss=0
        for s,r in records:
            t=datetime.fromisoformat(s["start"]).timestamp()
            # Recorder ISO stamps are truncated to seconds. Union times are approximate to about one second per batch.
            wall=float(r["wall_time_s"]);spans.append((t,t+wall))
            cpu+=float(r["user_cpu_s"])+float(r["system_cpu_s"]);rss=max(rss,int(r["max_rss_kib"]))
        union=[]
        for lo,hi in sorted(spans):
            if union and lo<=union[-1][1]:
                union[-1]=(union[-1][0],max(union[-1][1],hi))
            else: union.append((lo,hi))
        groups[key]={"commands":len(records),"sum_command_wall_s":sum(float(r["wall_time_s"]) for _,r in records),
                     "approx_active_wall_union_s":sum(b-a for a,b in union),"user_plus_system_s":cpu,
                     "largest_command_max_rss_kib":rss}
    cases=[read(d) for d in RAW.glob("*/sq*/evidence.json")]
    assert len(cases)==16
    native=list(OUT.glob("*/xeon.json"))
    scans={"gpu_containers_max":groups["capture_GPU"]["commands"],"guest_links_max":groups["guest"]["commands"],
           "qemu_trace_starts_max":groups["qemu"]["commands"],"decode_only_starts_max":groups["nested_decoder"]["commands"],
           "analytic_case_capacity_evaluations_max":sum(len(read(d)["points"]) for d in OUT.glob("*/analytical.json")),
           "calibration_O3_starts_max":groups["cal"]["commands"],"heldout_O3_starts_max":groups["test"]["commands"],
           "native_timing_jobs_max":groups["native"]["commands"]}
    assert all(scans[k]<=LOCK["budget"][k] for k in scans)
    assert len(native)==scans["native_timing_jobs_max"] and all(read(f)["batches"]==101 for f in native)
    total_gem={role:{"process_wall_sum_s":sum(r["gem5_wall_s"] for r in cases if r["role"]==role),
             "body_only_sum_s":sum(r["simulated_body_host_s"] for r in cases if r["role"]==role)} for role in ["cal","test"]}
    save(OUT/"BUDGET_USED.json",{"experimental_queue_closed":True,"wall_limit":None,"jobs_used_and_caps":{k:[v,LOCK["budget"][k]] for k,v in scans.items()},
          "new_fitted_coefficients":0,"rtl_runs":0,"synthesis_runs":0,"public_downloads":0,"final_artifact_sizes":"manifest.json",
          "groups_before_packaging":groups,"timed_gem5":total_gem,
          "accounting":"Command sum and approximate union for parallel steps. Inner zero-tick decoders already included in decode. GPU jobs sequential. No P8 claim.",
          "starts_no_experiment":["Initial GPU visibility check exited 9; approved offline runner used on two idle GPU invocations.",
             "First invocation of the stage dispatcher tools/queue.py guest failed during Python import before any guest job. Renamed own new dispatcher tools/run_cells.py to avoid a standard-library name collision."]})
    print("Every queue within count budget",scans)
def audit():
    verify(read(RUN/"manifest.start.json")["input_pins"])
    seal=read(OUT/"PREDICTION_SEAL.json");verify(seal["input_pins"])
    with (OUT/"HOLDOUT_CYCLES.csv").open() as fp: table=list(csv.DictReader(fp))
    with (OUT/"CAPACITY_RANK.csv").open() as fp: rank=list(csv.DictReader(fp))
    actual={}; abs_errors=defaultdict(list)
    for s in CASES.values():
        name=s["id"]
        vals=read(OUT/name/"analytical.json")["points"]
        orig=read(RUN/"raw/P2"/str(s["seed"])/"identity.json")
        assert orig["prefix"]["bitwise_rollout_match"] and orig["prefix"]["pass"]
        for e in orig["tensors"][name]["records"]:
            assert sha(RUN/"raw/P2"/str(s["seed"])/e["name"])==e["sha256"]
        for q in vals:
            raw=RAW/name/f"sq{q}"
            marker=next(json.loads(l) for l in (raw/"stdout.log").read_text().splitlines() if l.startswith('{"profile":'))
            y=(marker["end_ps"]-marker["start_ps"])/marker["clock_period_ps"]
            record=read(raw/"evidence.json")
            assert y==marker["cycles"]==record["cycles"] and sha(raw/"result.bin")==sha(RAW/name/"guest_output.bin")
            assert record["matched_region_macros"]==vals[q]["region_macros"]
            if s["split"]=="calibration": continue
            pred=seal["predictions"][name][q]
            anchor=pred["anchor"]
            k=str(LOCK["anchor_for_sq"][q])
            ar=RAW/anchor/f"sq{k}"
            anchor_marker=next(json.loads(l) for l in (ar/"stdout.log").read_text().splitlines() if l.startswith('{"profile":'))
            baseline=read(OUT/anchor/"analytical.json")["points"][k]["cycles"]
            recover=vals[q]["cycles"]+(anchor_marker["cycles"]-baseline)*s["rows"]/CASES[anchor]["rows"]
            assert isclose(pred["fused"],recover,abs_tol=1e-7)
            row=next(z for z in table if z["case"]==name and z["sq"]==q)
            assert float(row["gem5"])==y and isclose(recover,float(row["fused"]),abs_tol=1e-7)
            actual[(name,int(q))]=(y,recover)
            for k2 in ("fused","pure","sample_only"):
                ae=abs((float(row[k2])/y-1)*100)
                assert isclose(ae,abs(float(row[k2+"_signed_pct"])),abs_tol=1e-9)
                abs_errors[k2].append(ae)
    result=read(OUT/"ACCEPTANCE.json")
    for k,v in abs_errors.items():
        assert isclose(result["overall"][k]["mape_pct"],mean(v),abs_tol=1e-9)
        assert isclose(result["overall"][k]["max_ape_pct"],max(v),abs_tol=1e-9)
    band=[]; material=[]
    for z in rank:
        a,fa=actual[z["case"],int(z["from_sq"])]; b,fb=actual[z["case"],int(z["to_sq"])]
        def classify(x,y):
            if abs(x-y)<=max(x,y)*.01:return 0
            return 1 if y>x else -1
        ok=classify(a,b)==classify(fa,fb)
        assert ok==(z["band_ok"]=="True")
        band.append(ok)
        if classify(a,b):material.append(ok)
    assert result["accuracy_pass"] and max(abs_errors["fused"])<5
    assert len(actual)==len(rank)==12 and sum(band)==result["band_correct"] and sum(material)==result["material_correct"]
    assert result["rank_pass"]==all(band) and result["local_admission"]==(all(band) and result["accuracy_pass"])
    sq=read(OUT/"STACK_ENTRY_DIAGNOSIS.json")
    assert sq["cal_mul"]["4"]["entry_stores"][1]["latency_cycles"]==234
    assert all(sq[n]["4"]["accepted_store_misses"]==sq[n]["4"]["full_samples"]==0 for n in ("test_mul_a","test_mul_b"))
    b=read(OUT/"BUDGET_USED.json")
    audit_result={"reference_markers_rechecked":16,"blind_predictions_recomputed":12,"pair_signs_recomputed":12,
            "case_input_and_output_digests_rechecked":6,"budget_counts_checked":b["jobs_used_and_caps"],
            "accuracy_pass":result["accuracy_pass"],"rank_pass":result["rank_pass"],"unchanged_forecast":sha(OUT/"PREDICTION_SEAL.json")}
    save(OUT/"EVIDENCE_AUDIT.json",audit_result)
    def gate(i,res,p,desc):
        return {"id":i,"result":res,"limitation":desc,"evidence":[{"path":str(p.relative_to(RUN)),"sha256":sha(p),"description":desc}]}
    status={"schema_version":"1.0","phase":"P4","run_id":RUN.name,"status":"partial","scope":"Single-core warm Walker real row kernels, unseen seed 119, three SQ capacities.",
      "gates":[gate("CPU_SOURCE_PARITY","pass",OUT/"EVIDENCE_AUDIT.json","Two replayed prefixes and six real ELF regions matched."),
               gate("CPU_LOCAL_FUSED_5PCT","pass",OUT/"ACCEPTANCE.json","All points and both families passed locally; 48 entirely held out."),
               gate("CPU_SQ_DIRECTION","fail",OUT/"CAPACITY_RANK.csv","All four material directions correct and four false gaps on exact reference ties."),
               gate("CPU_DSE_SPEED","not_run",OUT/"BUDGET_USED.json","Local costs measured. Equal-quality DSE not evaluated.")],
      "science_claims":[{"claim":"The frozen fused predictor meets the 5% target in this local supported domain.","status":"supported","evidence_ids":["CPU_LOCAL_FUSED_5PCT"]},
                        {"claim":"This predictor can classify all significant and tied SQ pairs.","status":"contradicted","evidence_ids":["CPU_SQ_DIRECTION"]}],
      "blockers":["CPU capacity selection held pending independent tie classification. Full-window CPU, silicon accuracy and three-workload DSE efficiency remain unverified."],
      "costs":{"wall_time_s":None,"architectural_runs":16,"rtl_runs":0,"synthesis_runs":0,
               "per_stage_and_parallel_active_time":"derived/BUDGET_USED.json","wall_scope":"Per-stage actual wall and active union archived; no equal-quality DSE timing performed."},
      "next_steps":["Derive the entry stack-line state from the target mapping, isolate one-time warm-up from recurring row work and validate on a fresh seed with both ties and material rankings."]}
    jsonschema.validate(status,read(P3/"configs/task_pack/schemas/phase_status.schema.json"))
    save(phase/"phase_status.json",status)
    print(audit_result)
def manifest(check):
    path=RUN/"manifest.json"
    if check:
        m=read(path)
        assert all(sha(RUN/k)==v for k,v in m["files"].items())
        for k,p in m["volatile_at_close"].items():assert sha(RUN/k)==p
        jsonschema.validate(read(phase/"phase_status.json"),read(P3/"configs/task_pack/schemas/phase_status.schema.json"))
        for link in re.findall(r"\]\(([^)]+)\)",(phase/"PHASE_REPORT.md").read_text()):
            if not link.startswith("https://"): assert (phase/unquote(link)).is_file(),link
        print(f"Confirmed {len(m['files'])} immutable members, final commands/costs, schema and evidence links.")
    else:
        files={str(p.relative_to(RUN)):sha(p) for p in sorted(RUN.rglob("*")) if p.is_file() and not p.is_symlink()
               and WORK not in p.parents and p not in (path,RUN/"commands.log",RUN/"cost_ledger.csv")}
        size=lambda d:sum(p.stat().st_blocks*512 for p in d.rglob("*") if p.is_file() and not p.is_symlink())
        scratch=size(WORK);keep=size(RUN)-scratch
        assert scratch<LOCK["budget"]["scratch_bytes"] and keep+2**20<LOCK["budget"]["retained_bytes"]
        assert len([e for e in ledger() if e["event"]=="start"])==len([e for e in ledger() if e["event"]=="finish"])
        save(path,{"run":RUN.name,"start_manifest":sha(RUN/"manifest.start.json"),"files":files,"scratch_allocated_B":scratch,
            "retained_allocated_B_before_this_index":keep,"retained_limit_B":LOCK["budget"]["retained_bytes"],
            "scratch_limit_B":LOCK["budget"]["scratch_bytes"],"volatile_at_close":{n:sha(RUN/n) for n in ("commands.log","cost_ledger.csv")},
            "metadata_closure_command":"/usr/bin/python3 -B tools/close_run.py manifest && /usr/bin/python3 -B tools/close_run.py check",
            "cost_exclusion":"Housekeeping manifest and verification occur after closing command ledger; no experimental runs."})
        print("Sealed",len(files),"members.")
if sys.argv[1]=="costs": costs()
elif sys.argv[1]=="audit": audit()
else: manifest(sys.argv[1]=="check")
