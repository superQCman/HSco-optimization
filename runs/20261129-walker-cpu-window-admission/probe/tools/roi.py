"""Run one marked region. Warmup, guest output, and host costs are not timed guest ROI."""
import ctypes
import json
import os
import sys
import time
from pathlib import Path

import m5
from m5.objects import Root, TAGE, TAGEBase
P = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(P/'tools'))
from gem5_roi import build


def main():
    q, = map(int,sys.argv[1:]); lock = json.loads((P/'ROUND_LOCK.json').read_text())
    assert q in lock['q_order'] and os.sched_getaffinity(0) == {lock['host_cpu']}
    cfg = json.loads((P/'configs/ARCH.json').read_text()); arch = {**cfg['common'], **cfg['profiles'][f'sq{q}']}
    assert arch['store_queue'] == q and arch['predictor'] == 'tage' and arch['prefetch'] == 0
    period, remainder = divmod(10**12,cfg['clock_hz']); assert not remainder and period == 500
    guest = P/'raw/guest/walker'; d = Path(m5.options.outdir).resolve()
    assert d == P/'raw'/f'sq{q}'
    s = build(arch,cfg,str(guest)); shift = cfg['bp_inst_shift']
    s.cpu.branchPred = TAGE(instShiftAmt=shift, tage=TAGEBase(instShiftAmt=shift,speculativeHistUpdate=False))
    p = s.cpu.workload[0]; p.executable = str(guest); p.cmd = [lock['guest_argv0'],'gem5']
    out = d/'output.bin'; p.output = str(out)
    top = Root(full_system=False,system=s); m5.instantiate()
    api = ctypes.CDLL(str(P/'raw/guest/sq_probe.so'))
    api.attach_sq.argtypes = [ctypes.c_char_p,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint64]
    api.attach_sq.restype = ctypes.c_void_p
    api.sample_sq.argtypes = [ctypes.c_void_p,ctypes.c_bool]; api.sample_sq.restype = None
    api.finish_sq.argtypes = [ctypes.c_void_p]; api.finish_sq.restype = ctypes.c_int64
    def until(limit,cause):
        e = m5.simulate(limit*period)
        assert e.getCause() == cause, (cause,e.getCause(),e.getCode(),m5.curTick())
        return e
    until(lock['max_warmup_cycles'],'workbegin'); lo = m5.curTick()
    h = api.attach_sq(s.cpu.path().encode(),s.cpu.dcache.path().encode(),os.fsencode(d/'roi_trace.bin.gz'),lock['max_trace_records_per_q'])
    assert h
    m5.stats.reset(); api.sample_sq(h,True)
    start = time.monotonic_ns()
    try:
        until(lock['max_roi_cycles'],'workend'); hi = m5.curTick()
        elapsed = time.monotonic_ns()-start
    finally:
        records = api.finish_sq(h)
    assert 0<records<=lock['max_trace_records_per_q'] and hi>lo and (hi-lo)%period == 0
    m5.stats.dump()
    e = until(lock['max_output_cycles'],'exiting with last active thread context')
    assert e.getCode() == 0
    assert out.read_bytes() == (P/'raw/guest/oracle.bin').read_bytes()
    with (d/'measurement.json').open('x') as f:
        json.dump(dict(q=q, begin_tick=lo, end_tick=hi, cycles=(hi-lo)//period, ticks_per_cycle=period,
                       trace_records=records, roi_host_ns=elapsed, exit_tick=m5.curTick(), native_parity=True,
                       host_affinity=sorted(os.sched_getaffinity(0)), gem5_pid=os.getpid()),f,indent=2); f.write('\n')

if __name__ == '__m5_main__': main()
