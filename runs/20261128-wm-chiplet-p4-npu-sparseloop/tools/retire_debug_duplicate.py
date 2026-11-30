"""Retire only the replaced local -O0 paper worker after a checked release run."""
import os
from pathlib import Path
import signal
import subprocess

from common import ROOT, RUN, RAW, read, write
from score_paper import numeric_fields

def argv(pid):
    return [os.fsdecode(x) for x in (Path(f"/proc/{pid}")/"cmdline").read_bytes().split(b"\0") if x]

def main():
    verified = RAW/"paper_exact_masks_optimized/013_fig12_uniform_actual__L21__actual_data"
    check=read(verified/"status.json")
    assert check["status"]==0 and check["has_stats"]
    assert numeric_fields(verified/"timeloop-model.stats.txt")==numeric_fields(ROOT/check["case"]["reference"])
    active=RAW/"paper_fixed/009_fig12_uniform_actual__L07__actual_data"
    if (active/"status.json").exists():
        print("The original exact mask already returned. No process signaled.")
        return
    expect=read(active/"execution.json")
    matches=[]
    for line in subprocess.check_output(["ps","-u",str(os.getuid()),"-o","pid=,ppid=,comm="],text=True).splitlines():
        pid,ppid,name=line.split(maxsplit=2)
        if name!="timeloop-model":
            continue
        child=Path(f"/proc/{pid}")
        parent=Path(f"/proc/{ppid}")
        try:
            if (child/"cwd").resolve(strict=True)!=active or (parent/"cwd").resolve(strict=True)!=RUN:
                continue
            if child.stat().st_uid!=os.getuid() or parent.stat().st_uid!=os.getuid():
                continue
            if argv(pid)!=expect["argv"] or argv(ppid)!=["/usr/bin/python3","-B","tools/run_paper.py","fixed"]:
                continue
        except OSError:
            continue
        matches.append((pid,ppid))
    if not matches:
        print("The exact previous process pair was absent. No process signaled.")
        return
    assert len(matches)==1
    pid,ppid=matches[0]
    assert argv(pid)==expect["argv"] and argv(ppid)==["/usr/bin/python3","-B","tools/run_paper.py","fixed"]
    os.kill(int(ppid),signal.SIGTERM)
    os.kill(int(pid),signal.SIGTERM)
    write(RUN/"derived/SUPERSEDED_DEBUG_MODEL.json",{
        "scope":"One existing child of our own original fixed-map worker in the exact active L07 case.",
        "replacement":"Same author revision in official optimized SCons build after the complete L21 mask check matched the release.",
        "raw_evidence":"raw/P4/paper_fixed/009_fig12_uniform_actual__L07__actual_data/tool.log",
        "external_jobs_signaled":0})
    print("Retired the now superseded -O0 launched case. Partial outputs preserved.")

if __name__=="__main__":
    main()

