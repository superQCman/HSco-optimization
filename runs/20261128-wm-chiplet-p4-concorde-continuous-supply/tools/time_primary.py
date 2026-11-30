"""Independent primary-only wall cost on the same prospective points, using the sealed engine and coefficients."""
from continuous_inputs import *
from measure_new import seal_check
from run_supply import schedule
from front_model import reduced_table
from integrate import prepare,case_data
from release_model import hardware_input,queue_schedule
from capture import groups
from time import perf_counter_ns
from math import isclose
from tempfile import TemporaryDirectory
import subprocess
def core(table,reads,slices,levels,hw,arch,svc,weights,N):
    # The existing window head uses its untrimmed all-L1 queue count only for already-accounted time.
    full=case_data(table,reads,slices,levels,arch,N)
    trimmed=case_data(reduced_table(table),reads,slices,levels,arch,N)
    f=trimmed["features"]
    floor=N*(f["floor"]+sum(w*f[k] for k,w in weights.items()))
    ops,r,w,types=hw
    q0,q1,q2=[queue_schedule(ops,r,w,types,arch,svc,finite,cold)["cycles_until_last_commit"] for finite,cold in [(False,False),(True,False),(True,True)]]
    credit=max(0,q1-q0-sum(full["windows"]["all_l1"]["queue_excess"]))
    return floor+credit+q2-q1
def main():
    seal_check();frozen=read(OUT/"predictions.json");proto=read(CONF/"PRIMARY_TIMING_PROTOCOL.json")
    cells=[(i,x) for i,x in enumerate(read(CONF/"CASES.json")) if x["role"]=="holdout"]
    assert len(cells)==proto["max_existing_point_replays"]
    archs=read(SETTINGS)["profiles"];cfg=read(ARCH);pipe=read(DECODED/"configs/PUBLIC_PIPELINE.json");hits=read(CONF/"CACHE_SERVICE.json")
    svc=read(RELEASE/"configs/SERVICE_AND_RELEASE.json");svc["resident_read_cycles"]=hits["resident_ready_hit_cycles"]
    w=read(BASE/"derived/calibration.json")["coefficients"];meta=read(OUT/"serial_input_parity.json")
    times={};prep={};loads={};count=0;first=perf_counter_ns()
    for n in HOLD:
        t=perf_counter_ns();tr=read(tracepath(n));N=len(tr["instructions"]);body=list(groups(OUT/(n+"_body_uops.tsv.gz")))[:N];loads[n]=perf_counter_ns()-t
        for cache in PLAN["holdout"]["caches"]:
            gs=[(i,c) for i,c in cells if c["program"]==n and c["profile"].startswith(cache+"_q")]
            arch=archs[gs[0][1]["profile"]]
            tick=perf_counter_ns();tab,reads,slices,levels=prepare(tr,body,arch,cfg,pipe,hits);hardware=hardware_input(tr,body,arch,cfg,pipe);prep[n+"/"+cache]=perf_counter_ns()-tick
            for index,c in gs:
                k=c["key"];tick=perf_counter_ns();back=core(tab,reads,slices,levels,hardware,archs[c["profile"]],svc,w,N);split=perf_counter_ns()
                with TemporaryDirectory(dir=WORK) as td:
                    args=Path(td)/"point.txt";args.write_text(schedule(n,[(index,c)],archs,meta[n]))
                    cm=[str(RUN/"tools/continuous_events"),str(OUT/(n+".ir.gz")),str(args)]
                    r=subprocess.run(cm,check=True,text=True,capture_output=True);a,b=map(json.loads,r.stdout.splitlines())
                assert a["mode"]==0 and b["mode"]==1 and a["case"]==b["case"]==index
                cpi=(back+a["cycles"]-b["cycles"])/N;end=perf_counter_ns()
                assert a["cycles"]==frozen[k]["R"] and b["cycles"]==frozen[k]["H"]
                assert isclose(back,frozen[k]["B"],abs_tol=1e-7) and isclose(cpi,frozen[k]["methods"]["primary"],abs_tol=1e-10)
                times[k]={"backend_head_ns":split-tick,"IR_reread_process_and_both_schedules_ns":end-split,"compute_after_prep_ns":end-tick,"R_and_H_core_ns":a["scheduler_ns"]+b["scheduler_ns"],
                    "inclusive_single_cold_query_ns":loads[n]+prep[n+"/"+cache]+end-tick,"actual_cmd_with_ephemeral_config":cm,
                    "R":a["cycles"],"H":b["cycles"],"CPI":cpi};count+=1
    end=perf_counter_ns();data={"method":"Single measured sweep, natural OS caches, one CPU. Fresh process for each pair of continuous schedules, shared in-memory backend tables per program/cache. Includes both schedules. Inclusive cold means no prepared resources in memory, not a CPU cache flush.",
        "qualified_identical":count,"trace_input_read_ns":loads,"once_per_program_cache_prepare_ns":prep,"query":times,"elapsed_loop_ns":end-first,
        "sum_inclusive_shared_ns":sum(loads.values())+sum(prep.values())+sum(p["compute_after_prep_ns"] for p in times.values())}
    write(OUT/"primary_only_timing.json",data)
    assert (OUT/"primary_only_timing.json").stat().st_size<proto["output_bytes_cap"] and not list(WORK.iterdir())
    print(count,"identical primary predictions",round(data["sum_inclusive_shared_ns"]/1e9,4),"seconds including preparation",storage(),flush=True)
if __name__=="__main__":main()

