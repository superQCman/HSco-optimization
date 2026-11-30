"""Lean full-window O3 baseline: one process per SQ, warm state persists between real regions."""
import json
import sys
from pathlib import Path
from time import perf_counter_ns
import m5
from m5.objects import Root
root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/"runs/20261128-wm-chiplet-p4-concorde-speed-scale/tools"))
from gem5_speed_roi import branch_predictor,build_o3

def main():
    archfile,q,guest,casefile,canonical,scope=sys.argv[1:]
    cfg=json.loads(Path(archfile).read_bytes())
    arch={**cfg["common"],**cfg["profiles"]["sq"+q]};cases=json.loads(Path(casefile).read_bytes())
    system=build_o3(arch,cfg,guest)
    system.cpu.branchPred=branch_predictor(arch["predictor"],cfg["bp_inst_shift"])
    proc=system.cpu.workload[0]
    proc.executable=guest
    proc.cmd=[canonical,"gem5"]
    out=Path(m5.options.outdir)
    proc.output=str(out/"output.bin")
    top=Root(full_system=False,system=system)
    m5.instantiate()
    rows=[]
    prefix=scope=="ln_prefix"
    if prefix: assert [c["family"] for c in cases[:3]]==["ln_small","ln_mid","ln_full"]
    for c in (cases[:3] if prefix else cases):
        assert m5.simulate().getCause()=="workbegin",c["id"]
        lo=m5.curTick();w=perf_counter_ns()
        assert m5.simulate().getCause()=="workend"
        hi=m5.curTick();wall=perf_counter_ns()-w;period=10**12//cfg["clock_hz"]
        assert hi>lo and (hi-lo)%period==0
        rows.append({"id":c["id"],"begin":lo,"end":hi,"cycles":(hi-lo)//period,"roi_host_s":wall/1e9})
        print("ROI",q,c["id"],(hi-lo)//period,flush=True)
    e=m5.simulate()
    if prefix:
        assert e.getCause()=="workbegin"  # previous two outputs emitted; no multiply timing collected
    else:
        assert e.getCode()==0 and "exiting with last active thread context" in e.getCause()
    with (out/"reference.json").open("x") as f:json.dump({"sq":int(q),"period_ps":period,"argv":canonical,"scope":scope,"rows":rows},f)
if __name__=="__m5_main__":main()
