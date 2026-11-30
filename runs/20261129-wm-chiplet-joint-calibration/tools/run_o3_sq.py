"""Stock gem5 O3 setup with read-only SQ probes around the existing real ROI."""
import ctypes
import sys
from time import perf_counter_ns
from pathlib import Path
import json
import m5
from m5.objects import Root

ROOT=Path(__file__).resolve().parents[3]
SPEED=ROOT/"runs/20261128-wm-chiplet-p4-concorde-speed-scale/tools"
sys.path.insert(0,str(SPEED))
from gem5_speed_roi import branch_predictor, build_o3

def main():
    config_path,which,guest,oracle,commit_lib,sq_lib,cap=sys.argv[1:]
    config=json.loads(Path(config_path).read_text())
    arch={**config["common"],**config["profiles"][which]}
    system=build_o3(arch,config,guest)
    system.cpu.branchPred=branch_predictor(arch["predictor"],config["bp_inst_shift"])
    out=Path(m5.options.outdir).resolve()
    result=out/"result.bin"
    system.cpu.workload[0].output=str(result)
    root=Root(full_system=False,system=system)
    m5.instantiate()
    period=10**12//config["clock_hz"]
    commit=ctypes.CDLL(commit_lib)
    commit.record_commits.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint32,ctypes.c_uint64]
    commit.record_commits.restype=ctypes.c_void_p
    commit.stop_recording.argtypes=[ctypes.c_void_p]
    commit.stop_recording.restype=ctypes.c_int
    original=commit.record_commits(system.cpu.path().encode(),str(out/"commits.gz").encode(),int(cap),period)
    probe=ctypes.CDLL(sq_lib)
    probe.attach_sq.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint64]
    probe.attach_sq.restype=ctypes.c_void_p
    probe.sample_sq.argtypes=[ctypes.c_void_p,ctypes.c_bool]
    probe.sample_sq.restype=None
    probe.finish_sq.argtypes=[ctypes.c_void_p]
    probe.finish_sq.restype=ctypes.c_int64
    h=probe.attach_sq(system.cpu.path().encode(),system.cpu.dcache.path().encode(),str(out/"stores.gz").encode(),int(cap))
    assert h and original
    assert m5.simulate().getCause()=="workbegin"
    lo=m5.curTick()
    m5.stats.reset()
    probe.sample_sq(h,True)
    begin=perf_counter_ns()
    end=m5.simulate()
    wall=perf_counter_ns()-begin
    assert end.getCause()=="workend"
    hi=m5.curTick()
    probe.sample_sq(h,False)
    m5.stats.dump()
    commit_count=commit.stop_recording(original)
    last=m5.simulate()
    assert last.getCode()==0 and "exiting with last active thread context" in last.getCause()
    n=probe.finish_sq(h)
    assert n>0 and commit_count>0 and result.read_bytes()==Path(oracle).read_bytes()
    print(json.dumps({"profile":which,"clock_period_ps":period,"start_ps":lo,"end_ps":hi,
                      "cycles":(hi-lo)//period,"observer_records":n,"commit_observer_records":commit_count,
                      "target_roi_host_ns":wall}),flush=True)

if __name__=="__m5_main__":
    main()

