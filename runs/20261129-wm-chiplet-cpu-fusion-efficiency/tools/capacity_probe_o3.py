"""Passive queue probe restricted to the first original ROI of the unchanged 44-region executable."""
import ctypes
import json
import sys
from pathlib import Path
import m5
from m5.objects import Root
repo=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(repo/"runs/20261128-wm-chiplet-p4-concorde-speed-scale/tools"))
from gem5_speed_roi import build_o3,branch_predictor
def main():
    config,q,guest,canon,lib,cap,expected_bytes,*extra=sys.argv[1:]
    skip,sample_cycles=map(int,extra) if extra else (0,0)
    cfg=json.loads(Path(config).read_bytes());arch={**cfg["common"],**cfg["profiles"]["sq"+q]}
    s=build_o3(arch,cfg,guest);s.cpu.branchPred=branch_predictor(arch["predictor"],cfg["bp_inst_shift"])
    p=s.cpu.workload[0];p.executable=guest;p.cmd=[canon,"gem5"]
    d=Path(m5.options.outdir);out=d/"first_output.bin";p.output=str(out)
    top=Root(full_system=False,system=s);m5.instantiate()
    api=ctypes.CDLL(lib);api.attach_sq.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint64];api.attach_sq.restype=ctypes.c_void_p
    api.sample_sq.argtypes=[ctypes.c_void_p,ctypes.c_bool];api.sample_sq.restype=None
    api.finish_sq.argtypes=[ctypes.c_void_p];api.finish_sq.restype=ctypes.c_int64
    for _ in range(skip):
        assert m5.simulate().getCause()=="workbegin" and m5.simulate().getCause()=="workend"
    # The long region has two regular warm calls before its marker. Attach only at its entrance.
    handle=None
    def attach():
        return api.attach_sq(s.cpu.path().encode(),s.cpu.dcache.path().encode(),str(d/"stores.gz").encode(),int(cap))
    if not skip:handle=attach()
    assert m5.simulate().getCause()=="workbegin"
    if skip:handle=attach()
    assert handle
    lo=m5.curTick();m5.stats.reset();api.sample_sq(handle,True)
    if sample_cycles:
        assert m5.simulate(sample_cycles*500).getCause()=="simulate() limit reached"
        sample_end=m5.curTick();api.sample_sq(handle,False);count=api.finish_sq(handle)
    assert m5.simulate().getCause()=="workend"
    hi=m5.curTick()
    if not sample_cycles:
        sample_end=hi;api.sample_sq(handle,False);count=api.finish_sq(handle)
    m5.stats.dump();assert count>0
    # Leave the CPU running only until its original output syscall has emitted the selected region.
    n=int(expected_bytes)
    while not out.is_file() or out.stat().st_size<n:
        stop=m5.simulate(500*2048).getCause()
        if stop!="simulate() limit reached":
            assert out.is_file() and out.stat().st_size==n,stop
            break
    assert out.stat().st_size==n
    (d/"measurement.json").write_text(json.dumps({"begin":lo,"end":hi,"cycles":(hi-lo)//500,"records":count,"sample_end":sample_end}))
if __name__=="__m5_main__":main()
