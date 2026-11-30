"""Re-run the exact analytical mapping and reconcile its cycle boundary with RTL."""
import os
import runpy
import subprocess
import sys

from common import *

LOCK=RUN/"configs/TIMELOOP_TAIL_BOUNDARY_LOCK.json"
SOURCE=BASE/"configs/NPU_FRAGMENT_TIMELOOP.yaml"
MODEL=TL_HOME/"build/timeloop-model"

def freeze():
    p=[SOURCE,MODEL,TL_HOME/"build/libtimeloop-model.so",
       BASE/"derived/npu_fragment_comparison.json", RUN/"configs/RTL_TRIALS.json"]
    write(LOCK,{"model_calls_max":1,"wall_limit":None,"uses_historical_pinned_fp32_pure_gemm_mapping":True,
                "pins":{relative(x):sha(x) for x in p}})

def compare():
    for name,value in read(LOCK)["pins"].items():
        assert sha(ROOT/name)==value,name
    out=RAW/"timeloop_real_tail"
    out.mkdir()
    command=[str(MODEL),str(SOURCE)]
    env=dict(os.environ,LD_LIBRARY_PATH=os.pathsep.join(map(str,[MODEL.parent,SYSROOT/"lib"])))
    write(out/"command.json",{"argv":command,"cwd":str(out),"ld_library_path":env["LD_LIBRARY_PATH"]})
    subprocess.run(command,cwd=out,env=env,check=True)
    reader=runpy.run_path(str(BASE/"tools/check_baseline.py"))["timeloop_counts"]
    t=reader(out/"timeloop-model.stats.txt")
    old=read(BASE/"derived/npu_fragment_comparison.json")
    assert t==old["analytical_counts"]
    rtl=read(RUN/"derived/TIMING_PAIR_84_85_86.json")
    m,n,k=old["mnk"]
    waves=n//16
    assert m==1 and n%16==0 and t["Cycles"]==waves*k and t["Computes"]==3072
    data_counts=t["dram_data_scalar_actions_per_instance"]
    packed=[data_counts["A"]["reads"]*4,data_counts["B"]["reads"]*4,data_counts["Z"]["updates"]*4]
    assert packed==[96,12288,512]
    counts={"Timeloop_pure_iterations":t["Cycles"],"active_hop_fill_drain":waves*((m-1)+(16-1)),
            "wave_clears":waves,"vector_bias_epilogue":(m*n+15)//16}
    result=sum(counts.values())
    assert result==rtl["stages"]["85"]["RTL_cycles"]==rtl["stages"]["85"]["new_cycles"]
    write(RUN/"derived/REAL_TIMELOOP_VS_RTL.json",{
        "mnk":[m,n,k],"pure_GEMM_mac":t["Computes"],"pure_GEMM_bytes":packed,
        "analytical_aligned_cycle_breakdown":counts,"aligned_total_cycles":result,
        "RTL_local_compute_cycles":rtl["stages"]["85"]["RTL_cycles"],
        "P3_native_physical_event_cycles":rtl["stages"]["85"]["P3_cycles"],
        "raw_model_scope":"Independent model count for pure FP32 GEMM mapping. The MAC loop granularity omits explicit OS skew, clear, bias and DMA.",
        "DMA_prediction_evidence":"derived/TIMING_PAIR_84_85_86.json"})
    print("Timeloop matched frozen pure mapping",t["Cycles"],"cycles; matched full local compute",result)

if __name__=="__main__":
    {"freeze":freeze,"compare":compare}[sys.argv[1]]()

