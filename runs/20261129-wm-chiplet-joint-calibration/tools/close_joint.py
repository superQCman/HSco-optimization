"""Validate the phase record and seal this joint round's archive."""
import argparse
from datetime import datetime
import jsonschema

from common import *

STATUS=RUN/"phases/P4/phase_status.json"
BUDGET=OUT/"BUDGET_USED.json"
ARCHIVE=RUN/"manifest.json"
SCHEMA=P3/"configs/task_pack/schemas/phase_status.schema.json"

def all_files(base):
    return sorted(p for p in base.rglob("*") if p.is_file())

def evidence(*files):
    return [{"path":name,"sha256":digest(RUN/name),"description":"Matched local evidence in the joint round."}
            for name in files]

def gate(name, result, limitation, *files):
    return {"id":name,"result":result,"limitation":limitation,"evidence":evidence(*files)}

def claim(status, message, *names):
    return {"claim":message,"status":status,"evidence_ids":list(names)}

def cost_accounting():
    with (RUN/"cost_ledger.csv").open(newline="") as f:
        ledger=list(csv.DictReader(f))
    assert ledger and all(r["exit_code"]=="0" for r in ledger),[(r["id"],r["exit_code"]) for r in ledger]
    calls=[json.loads(row) for row in (RUN/"commands.log").read_text().splitlines()]
    begun={r["id"]:r for r in calls if r["event"]=="start"}
    done={r["id"]:r for r in calls if r["event"]=="finish"}
    assert set(begun)==set(done)=={r["id"] for r in ledger}
    assert len(calls)==2*len(ledger)
    stamps=[datetime.fromisoformat(r["start"]) for r in begun.values()]+[datetime.fromisoformat(r["finish"]) for r in done.values()]
    used=read(OUT/"JOINT_WINDOW_COMPARISON.json")
    cfg=read(CONF/"ROUND_GATE.json")["queue_budgets"]
    lock=read(CONF/"STORAGE_REFERENCE_LOCK.json")
    downloads=read(RUN/"environment/ramulator_source.json")
    cap=cfg["storage_and_reference"]
    retained=sum(p.stat().st_size for p in all_files(RUN) if "runtime" not in p.relative_to(RUN).parts)
    scratch=sum(p.stat().st_size for p in all_files(WORK))
    costs={"wall_time_s":(max(stamps)-min(stamps)).total_seconds(),
           "sum_command_wall_time_s":sum(float(r["wall_time_s"]) for r in ledger),
           "host_CPU_time_s":sum(float(r["user_cpu_s"])+float(r["system_cpu_s"]) for r in ledger),
           "delegate_wall_time_s":float(next(r["wall_time_s"] for r in ledger if r["id"]=="delegate_cpu_store_forensics")),
           "delegate_billed_cost":None,
           "peak_command_RSS_KiB":max(int(r["max_rss_kib"]) for r in ledger),
           "architectural_runs":len(starts("o3_joint"))+len(lock["cases"])*len(lock["mappers"])+used["tested_direct_operator_variants"],
           "new_O3":len(starts("o3_joint")), "new_O3_cap":cfg["cpu"]["o3_starts_max"],
           "new_SQ_observer_builds":len(starts("build_joint_sq_probe")), "new_SQ_observer_build_cap":cfg["cpu"]["observer_builds_max"],
           "DDR_builds":sum(r in begun for r in ("build_stock_ramulator","build_ddr_reference","build_stateful_ddr_reference")),
           "DDR_builds_cap":cfg["backend"]["build_attempts_max"],
           "DDR_contexts_table_pairs":len(lock["cases"])*len(lock["mappers"]),
           "DDR_contexts_live_recipe":used["tested_direct_operator_variants"],
           "DDR_64B_requests":used["measured_backend_64B_requests"],"DDR_64B_request_cap":cap["cap_independent_reference_transactions"],
           "unique_length_directions":lock["unique_lengths_by_direction"],
           "unique_length_direction_cap":cap["cap_unique_length_direction_pairs"],
           "full_window_evaluations":used["full_evaluations"],"full_window_evaluation_cap":cap["cap_full_window_evaluations"],
           "public_archives":len(downloads),"public_archives_cap":cfg["backend"]["downloads_max"],
           "public_archive_bytes":sum(item["bytes"] for item in downloads.values()),
           "public_archive_cap_bytes":cfg["backend"]["compressed_bytes"],
           "retained_bytes_at_preseal":retained,"retained_bytes_cap":cfg["limits"]["retained_bytes"],
           "scratch_bytes_at_preseal":scratch,"scratch_bytes_cap":cfg["limits"]["scratch_bytes"],
           "partitions_logged":len(ledger),"synthesis_runs":0,"rtl_runs":0,"GPU_jobs":0,"GPU_hours":0,
           "physics_wall_limit_s":None,
           "scope":"Distinct gem5 and DDR-controller contexts counted as architectural runs, independent recipe evaluations listed separately. End-of-run file sizes, per-command RSS and host process time. Wall span includes concurrent work; later archive-only verification is not part of measured experiments."}
    for used,limit in (
        ("new_O3","new_O3_cap"),("DDR_builds","DDR_builds_cap"),("DDR_64B_requests","DDR_64B_request_cap"),
        ("unique_length_directions","unique_length_direction_cap"),("full_window_evaluations","full_window_evaluation_cap"),
        ("public_archives","public_archives_cap"),("public_archive_bytes","public_archive_cap_bytes"),
        ("retained_bytes_at_preseal","retained_bytes_cap"),("scratch_bytes_at_preseal","scratch_bytes_cap")):
        assert costs[used]<=costs[limit],(used,limit)
    return costs

def phase(costs):
    gates=[
       gate("TRACE_IDENTITY_A19","pass","Frozen functional identity and serialized legal mappings. No target timing counters used as predictor inputs.",
             "configs/ROUND_GATE.json","manifest.start.json","derived/WINDOW_NEUTRAL_WORK.json"),
       gate("CPU_WRITE_QUEUE_DIAGNOSIS_A21","pass","Same actual eight-call LayerNorm, five paired gem5 interventions; localize credit and service boundaries.",
            "derived/CPU_SQ_COMPARISON.csv","derived/CPU_SQ_FORENSICS.json","derived/JOINT_EVIDENCE_AUDIT.json"),
       gate("CPU_TIMING_ADMISSION_5PCT_A20","fail","Preserved predictor with heldout errors of 7.16% and 7.63%; no timing replacement.",
            "derived/CPU_CORRECTED_SEAL.json","derived/CPU_SQ_FINAL.json"),
       gate("DUAL_TILE_STORAGE_DIAGNOSIS_A21","pass","Actual trajectory request shapes with two independent address layouts and selected continuous operator checks.",
            "derived/DDR_REAL_DUAL_TILE.csv","derived/STORAGE_SELECTED_EVENTS.csv","derived/STORAGE_SELECTED_OPS.csv"),
       gate("PACKED_XOR_DRAM_SERVICE_A20","pass","Declared MOP4CLXOR staging only. A different address map is a different support domain.",
            "derived/DDR_SERVICE_ADMISSION.json","derived/DDR_SERVICE_ERRORS.csv"),
       gate("LINEAR_MAP_DRAM_SERVICE_A20","fail","Frozen single-cadence analytical service misses 5% maximum in both directions under RoBaRaCoCh.",
            "derived/DDR_SERVICE_ADMISSION.json","derived/DDR_SERVICE_ERRORS.csv"),
       gate("SCOPED_FULL_WINDOW_ORDER_A21","pass","Independent component composition over all 32 steps. Common CPU cancels under fixed admission; staged addresses and modeled D2D shared.",
            "derived/JOINT_WINDOW_COMPARISON.json","derived/WINDOW_LATENCY_BY_ACTION.csv","derived/JOINT_EVIDENCE_AUDIT.json"),
       gate("TARGET_ABSOLUTE_TIMING","blocked","Independent complete CPU and target bank/port/clock/D2D evidence needed.",
            "derived/CPU_COMMON_PROXY.json","configs/WINDOW_REFERENCE_SEAL.json"),
       gate("P5_TIMING_AND_PPA","not_run","No new RTL or synthesis in scope."),
       gate("AUTHOR_FULL_ARTIFACTS","blocked","Exact original artifacts remain incomplete; public and local qualified inputs allow other gates.",
            "derived/AUTHOR_ARTIFACT_GAPS.json"),
       gate("ENVIRONMENT_GIT_A01","blocked","This workspace exposes no readable Git HEAD or tracked worktree metadata; pinned inputs and reproducible logs available.",
            "environment/host.json","manifest.start.json"),
       gate("FROZEN_BUDGET_A32","pass","All logged simulation/build queues and counts at or below their frozen limits.",
            "derived/BUDGET_USED.json","cost_ledger.csv")]
    return {"schema_version":"1.0","phase":"P4","run_id":RUN.name,"status":"partial",
       "scope":"Walker-walk seed 106, two legal SRAM maps at shared serial ATen admission. Public analytical method, matching independent device-level checks and nominal conditional full-window order.",
       "gates":gates,
       "science_claims":[
          claim("supported","Warm cache service medians agree, but CPU rename credit starvation and physical occupancy are distinct.", "CPU_WRITE_QUEUE_DIAGNOSIS_A21"),
          claim("contradicted","The carried CPU predictor meets 5% error on the two new real LayerNorm queue capacities.", "CPU_TIMING_ADMISSION_5PCT_A20"),
          claim("supported","The same storage bytes and dependencies can experience different DDR and following DMA waits under address mapping changes.", "DUAL_TILE_STORAGE_DIAGNOSIS_A21"),
          claim("supported","640 KiB precedes 480 KiB for each tested address mapping under this admitted schedule.", "SCOPED_FULL_WINDOW_ORDER_A21"),
          claim("inconclusive","Absolute target timing, validated end-to-end DSE speed/accuracy, or PPA across three WMs.", "TARGET_ABSOLUTE_TIMING","P5_TIMING_AND_PPA")],
       "blockers":["Concorde author and original platform artifacts; L07 true mask and author SCNN reference absent.",
                   "CPU reference scope limited to one actual kernel; queue capacity heldout gate failed.",
                   "Real SRAM bank/ports, D2D handshake and frequencies, absolute full-target timing and PPA unavailable in this round.",
                   "Git HEAD and dirty-patch source unavailable in the current mounted project."],
       "costs":costs,
       "next_steps":["Pair one more distinct real CPU section, represent delayed IEW-to-rename credits and port readiness explicitly, test an independent real WM holdout.",
                     "Freeze SRAM bank and shared DMA service arbitration and DDR address mapping; test the same two-Tile tail and natural replan requests on RTL.",
                     "Run separate Walker scenarios for a matched whole-window result and then finite P6 DSE. Preserve P7/P8 gates for all three WMs."]}

def seal():
    costs=cost_accounting()
    write(BUDGET,costs)
    status=phase(costs)
    jsonschema.validate(status,read(SCHEMA))
    write(STATUS,status)
    chosen=[p for p in all_files(RUN) if "runtime" not in p.relative_to(RUN).parts]
    chosen.extend([WORK/"ddr_reference",WORK/"libddr_reference.so",WORK/"sq_probe.so",
                   WORK/"ramulator2-src/libramulator.so",*sorted(WORK.glob("*.tar.gz"))])
    manifest={"run_id":RUN.name,"status":str(STATUS.relative_to(RUN)), "inputs":read(RUN/"manifest.start.json")["pins"],
              "files":{str(p.relative_to(RUN)):{"sha256":digest(p),"size_B":p.stat().st_size} for p in chosen},
              "raw_commands":"commands.log",
              "reproduce_archive_check":"/usr/bin/python3 -B tools/close_joint.py --check",
              "git":read(RUN/"environment/host.json")["git"],
              "scope":"Completed measured commands and reference products. Runtime includes the sealed binaries and source archives; CMake intermediates excluded.",
              "costs":costs}
    write(ARCHIVE,manifest)

def check():
    manifest=read(ARCHIVE)
    assert RUN.name==manifest["run_id"]
    verify_pins(manifest["inputs"])
    status=read(STATUS)
    jsonschema.validate(status,read(SCHEMA))
    assert status["costs"]==manifest["costs"]==read(BUDGET)
    for name,entry in manifest["files"].items():
        path=RUN/name
        assert path.stat().st_size==entry["size_B"] and digest(path)==entry["sha256"],name
    for case in status["gates"]:
        for item in case["evidence"]:
            assert digest(RUN/item["path"])==item["sha256"]
    print("Verified joint round phase schema and",len(manifest["files"]),"archived files.",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check",action="store_true")
    check() if p.parse_args().check else seal()

