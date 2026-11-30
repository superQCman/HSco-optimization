"""Only architectural bytes, uops, past-trained predictions and data requests; no timing fields."""
import ctypes as C,json,sys
from pathlib import Path
import m5
from m5.objects import Root,CommMonitor
run=Path(__file__).resolve().parents[1]
paper=run.parent/"20261127-wm-chiplet-p4-concorde-paper-repro"
sys.path.insert(0,str(paper/"tools"))
from gem5_replay import branch_predictor,atomic_cpu
def main():
    settings,p,guest,gold,decoder_path,bp_path,access_path=sys.argv[1:]
    cfg=json.loads(Path(settings).read_text());limits=json.loads((run/"configs/BUDGET_LOCK.json").read_text())["budget"]
    sysobj=atomic_cpu(cfg,guest,branch_predictor("tage",cfg["bp_inst_shift"]))
    sysobj.dataMonitor=CommMonitor()
    sysobj.cpu.dcache_port.splice(sysobj.dataMonitor.cpu_side_port,sysobj.dataMonitor.mem_side_port)
    out=Path(m5.options.outdir).resolve()
    sysobj.cpu.workload[0].output=str(out/"guest_result.bin")
    root=Root(full_system=False,system=sysobj);m5.instantiate()
    dec,br,mem=[C.CDLL(s) for s in (decoder_path,bp_path,access_path)]
    ptr=C.c_void_p;char=C.c_char_p;ui=C.c_uint
    dec.start_decode.argtypes=[char,char,ui];br.branch_start.argtypes=[char,char,char,ui];mem.access_start.argtypes=[char,char,char,ui]
    for f in (dec.start_decode,br.branch_start,mem.access_start):f.restype=ptr
    for f in (dec.end_decode,br.branch_end,mem.access_end):f.argtypes=[ptr];f.restype=C.c_int
    cpu=sysobj.cpu.path().encode();h=dec.start_decode(cpu,str(out/"uops.tsv.gz").encode(),limits["max_serial_uops_per_elf"])
    b=br.branch_start(cpu,sysobj.cpu.branchPred.path().encode(),str(out/"branch.tsv.gz").encode(),limits["max_branch_events"])
    a=mem.access_start(cpu,sysobj.dataMonitor.path().encode(),str(out/"access.tsv.gz").encode(),limits["max_serial_packets_per_elf"])
    assert h and b and a
    try:
        assert m5.simulate().getCause()=="workbegin";m5.stats.reset()
        assert m5.simulate().getCause()=="workend";m5.stats.dump()
    finally: nu,nb,nd=dec.end_decode(h),br.branch_end(b),mem.access_end(a)
    assert 0<nb<=nu<=limits["max_serial_uops_per_elf"] and 0<nd<=limits["max_serial_packets_per_elf"]
    ev=m5.simulate();assert ev.getCode()==0 and "exiting with last active thread context" in ev.getCause()
    assert (out/"guest_result.bin").read_bytes().hex()==gold
    print(json.dumps({"guest":guest,"gold":gold,"uops":nu,"ctrl":nb,"memory_packets":nd,"emitted_timing_features":0}))
if __name__=="__m5_main__":main()

