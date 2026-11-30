"""Freeze the real windows, old code references and declared hardware before any jobs."""
from datetime import datetime, timezone
import os
import shutil
import subprocess

from base import *

def main():
    cfg=read(LOCK)
    assert [e["id"] for e in history()]==["freeze_experiment"], history()
    work=read(JOINT/"derived/WINDOW_NEUTRAL_WORK.json")
    ir=read(LOGIC)
    old=read(P3/"raw/P2/td_capture/trace.json")
    assert len(old["steps"])==32 and work["trace_sha256"]==sha(LOGIC)
    for name in ("primary_holdout","fallback_holdout"):
        h=cfg["cpu"][name]
        meta=ir["nodes"][h["logical_event"]]
        assert meta["name"]==h["operator"] and meta["logical_step"]==h["step"]
    assert old["steps"][1]["path"]=="replan"
    local={s["op"] for s in work["local_strata"]}
    assert {cfg["npu"]["development_op"],cfg["npu"]["holdout_op"]}<=local
    old_scenario=read(P3/"configs/TD_SCENARIO.json")
    assert cfg["window"]["seed"]!=old_scenario["seed"]
    cp=H100/old_scenario["checkpoint"]
    assert sha(cp)==old_scenario["checkpoint_sha256"]
    file_list=[LOCK,LOGIC,cp,GEM5,H100/"scripts/l1_episode.py",
               CPU/"raw/P4/aten_output.bin",CPU/"raw/P4/real_roi_provenance.json",
               JOINT/"derived/WINDOW_NEUTRAL_WORK.json",JOINT/"derived/CPU_SQ_FORENSICS.json",
               JOINT/"derived/CPU_BASE_FORECAST.json",JOINT/"derived/CPU_SQ_FINAL.json",
               JOINT/"runtime/work/sq_probe.so",JOINT/"tools/run_o3_sq.py",
               CONCORDE/"tools/continuous_events.cpp",CONCORDE/"tools/continuous_events",
               JOINT/"configs/baseline_cpu_schedule.txt",
               NPU/"derived/REAL_TENSOR_IDENTITY.json",NPU/"derived/RTL_SERVICE_ERRORS.csv",
               NPU/"derived/SERVICE_ADMISSION.json",NPU/"derived/DIRECT_AND_COMPOSED_RTL_MATCH.json",
               JOINT/"derived/DDR_SERVICE_ADMISSION.json",
               P3/"configs/TD_SCENARIO.json",P3/"configs/effective_A.json",P3/"configs/effective_B.json",
               P3/"raw/P2/td_capture/trace.json",P3/"raw/P2/td_capture/equivalence.json",
               *sorted((P3/"model_snapshot").glob("*.py")),
               *sorted((NPU/"sources/vendor/verilog-axi").glob("*.v"))]
    env={}
    for name,args in (("head",["rev-parse","--verify","HEAD"]),("patch",["diff","--binary","HEAD"])):
        x=subprocess.run(["git",*args],cwd=ROOT,capture_output=True,check=False)
        env[name]={"exit_code":x.returncode,"first_stderr":x.stderr.decode(errors="replace").splitlines()[:1]}
        if x.returncode==0:
            saved=RUN/"environment"/f"git_{name}.txt"
            with saved.open("xb") as f:
                f.write(x.stdout)
    write(RUN/"environment/host.json",{"os":list(os.uname()),"affinity":sorted(os.sched_getaffinity(0)),
          "tools":{n:shutil.which(n) for n in ("docker","qemu-x86_64","gcc","g++","nvidia-smi","iverilog")},
          "git":env,"cuda_devices_visible_in_worker":Path("/dev/nvidia0").exists()})
    write(RUN/"manifest.start.json",{"run_id":RUN.name,"frozen_utc":datetime.now(timezone.utc).isoformat(),
          "budget_sha256":sha(LOCK),"input_pins":pins(file_list)})
    print("Frozen inputs:",len(file_list),"CPU real holdout & prior refs, real dual-Tile op5/op2071, new Walker seed",cfg["window"]["seed"])

if __name__=="__main__":
    main()
