"""Retire only the optional duplicate full-block runner after accepted evidence."""
import os
from pathlib import Path
import signal
import subprocess

from common import RUN, RAW, read, write

def proc_cmd(pid):
    return [os.fsdecode(x) for x in (Path(f"/proc/{pid}")/"cmdline").read_bytes().split(b"\0") if x]

def main():
    evidence=RUN/"derived"
    proof=read(evidence/"ARRAY_COMPOSED_REFERENCE.json")
    check=read(evidence/"TIMING_PAIR_84_85_86.json")
    rank=read(evidence/"AB_RERANK.json")
    assert len(proof["independently_simulated_whole_controls"])==2
    assert proof["unique_measured_wave_units"]==10
    assert len(proof["array_rows_by_id"])==check["holdout"]["array"]["sample_count"]==19
    assert check["holdout"]["dma"]["sample_count"]==26
    assert all(v["new_worst_ape_pct"]<=5 for v in check["holdout"].values())
    assert all(not k["unsupported_local_service_keys"] for k in rank["candidates"].values())

    directory=RAW/"rtl_simulations"
    active=read(directory/"array_holdout.launch.json")
    log=RUN/active["raw_log"]
    if log.stat().st_size or (directory/"array_holdout.status.json").exists():
        print("The direct duplicate returned output or a known result. No process signaled.")
        return
    programs=[]
    for line in subprocess.check_output(["ps","-u",str(os.getuid()),"-o","pid=,ppid=,comm="],text=True).splitlines():
        pid,ppid,label=line.split(maxsplit=2)
        if label!="vvp":
            continue
        child=Path(f"/proc/{pid}")
        parent=Path(f"/proc/{ppid}")
        try:
            if (child/"cwd").resolve(strict=True)!=RUN or (parent/"cwd").resolve(strict=True)!=RUN:
                continue
            if child.stat().st_uid!=os.getuid() or parent.stat().st_uid!=os.getuid():
                continue
            if proc_cmd(pid)==active["argv"] and proc_cmd(ppid)==["/usr/bin/python3","-B","tools/run_rtl.py","holdout"]:
                programs.append(pid)
        except OSError:
            continue
    if not programs:
        print("The exact duplicate process was absent. No process signaled.")
        return
    assert len(programs)==1
    pid=programs[0]
    assert proc_cmd(pid)==active["argv"]
    os.kill(int(pid), signal.SIGTERM)
    write(evidence/"DIRECT_FULL_BLOCK_SCOPE.json",{
        "status":"superseded_after_coverage_pass",
        "completed_whole_block_controls":2,"observed_wave_types":10,
        "validated_composed_shape_keys":19,"direct_DMA_holdout_keys":26,
        "all_other_direct_full_block_results":None,
        "reason":"The same local event was run in actual FP32, all service keys already have a checked nominal composition, and two independent complete held-out blocks agree exactly. The optional repeated whole-block batch adds duplicate coverage.",
        "trial_plan":active,"only_this_runs_child_signaled":True})
    print("Retired only the optional direct duplicate. The owner remains to write exit and actual cost.")

if __name__=="__main__":
    main()

