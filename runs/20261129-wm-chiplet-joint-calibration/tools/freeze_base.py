"""Record identities and author gaps before running references."""
from datetime import datetime,timezone
import os
import subprocess
from common import *

def main():
    plan=read(CONF/"ROUND_GATE.json")
    ifaces=[NPU/"sources/BACKENDS.json",NPU/"derived/AB_RERANK.json",NPU/"derived/RTL_SERVICE_ERRORS.csv",
            NPU/"derived/SERVICE_ADMISSION.json",NPU/"derived/DIRECT_AND_COMPOSED_RTL_MATCH.json",
            NPU/"derived/L07_INTERRUPTION.json",NPU/"derived/REAL_TIMELOOP_VS_RTL.json"]
    user_trace=[P3/"raw/P2/td_capture/qualification.json",P3/"raw/P2/td_capture/equivalence.json",
                P3/"raw/P2/td_capture/trace.json",LOGIC]
    for n in ("A","B"):
        user_trace += [P3/f"configs/effective_{n}.json", P3/f"derived/candidate_{n}/physical_events.jsonl.gz",
                       NPU/f"derived/replay_{n}/evaluation_result.json",
                       NPU/f"derived/replay_{n}/physical_events.jsonl.gz"]
    cpu=[GEM5,ELF,CPU/"raw/P4/guest_output.bin",CPU/"derived/qualified_body_transactions.json.gz",
         CPU/"derived/walker_layernorm.ir.gz",CPU/"derived/walker_layernorm_functional.json.gz",
         CPU/"derived/walker_layernorm_body_uops.tsv.gz",CPU/"configs/ARCHITECTURES.json",
         CPU/"configs/TIMING.json", CPU/"configs/CACHE_SERVICE.json",CPU/"configs/schedule_public_o3.txt",
         CPU/"derived/gem5_reference.json",CPU/"derived/concorde_prediction.json"]
    git={}
    for key,argv in (("commit",["rev-parse","--verify","HEAD"]),("diff",["diff","--binary","HEAD"])):
        res=subprocess.run(["git",*argv],cwd=ROOT,capture_output=True,check=False)
        git[key]={"exit":res.returncode, "stderr_first":res.stderr.decode(errors="replace").splitlines()[:1]}
        if not res.returncode:
            name="git_"+key+".txt"
            (RUN/"environment"/name).write_bytes(res.stdout)
            git[key]["path"]=name
    write(RUN/"environment/host.json",{"machine":os.uname().machine,"kernel":os.uname().release,
          "cpu_affinity":sorted(os.sched_getaffinity(0)),"git":git,"python":os.sys.version})
    author_check=read(NPU/"derived/L07_INTERRUPTION.json")
    assert author_check["exit_code"]==143 and not author_check["complete"]
    write(OUT/"AUTHOR_ARTIFACT_GAPS.json",{"related_author_deficits":plan["author_deficits"],
          "prior_npu_L07_status":author_check["exit_code"],
          "scope":"No author-package attempts launched. Existing qualified fragments and public references enable independent progress."})
    write(RUN/"manifest.start.json",{"run_id":RUN.name,"frozen_utc":datetime.now(timezone.utc).isoformat(),
                  "pins":pins([CONF/"ROUND_GATE.json",*ifaces,*user_trace,*cpu]),
                  "scope":"Original Walker 32-step trajectory, candidate mapping and device references. Author deficits recorded separately."})
    print("Frozen real trace, CPU guest, A/B maps and previous nominal RTL service evidence.")

if __name__=="__main__":
    main()

