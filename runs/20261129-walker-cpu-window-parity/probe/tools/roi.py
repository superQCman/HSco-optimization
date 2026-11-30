"""Run a single frozen capacity. Output emission and ROI evidence do not require detail tracing."""
import ctypes as C
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import m5
from m5.objects import Root, TAGE, TAGEBase

P = Path(__file__).resolve().parents[1]
A = P.parents[1]/'20261129-walker-cpu-window-admission/probe'
sys.path.insert(0, str(P/'tools'))
from gem5_roi import build


def read(p):
    return json.loads(p.read_text())


def save(p, result):
    with p.open('x') as f:
        json.dump(result, f, indent=2)
        f.write('\n')


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    q, = map(int, sys.argv[1:])
    lock = read(P/'ROUND_LOCK.json')
    assert q in lock['q_order'] and os.sched_getaffinity(0) == {lock['host_cpu']}
    cfg = read(A/'configs/ARCH.json')
    arch = {**cfg['common'], **cfg['profiles'][f'sq{q}']}
    assert arch['store_queue'] == q and arch['predictor'] == 'tage' and arch['prefetch'] == 0
    period, rem = divmod(10**12, cfg['clock_hz'])
    assert not rem and period == 500
    guest = A/'raw/guest/walker'
    identity = read(A/'raw/guest/identity.json')
    guest_hash = sha(guest)
    assert guest_hash == identity['executable_sha256']
    d = Path(m5.options.outdir).resolve()
    assert d == P/'raw'/f'sq{q}' and (d/'attempt.json').is_file()
    s = build(arch, cfg, str(guest))
    shift = cfg['bp_inst_shift']
    s.cpu.branchPred = TAGE(instShiftAmt=shift, tage=TAGEBase(instShiftAmt=shift, speculativeHistUpdate=False))
    p = s.cpu.workload[0]
    guest_argv = [lock['guest_argv0'], 'gem5']
    p.executable, p.cmd = str(guest), guest_argv
    out = d/'output.bin'
    p.output = str(out)
    root = Root(full_system=False, system=s)
    m5.instantiate()
    api = C.CDLL(str(P/'raw/observer/sq_probe.so'))
    u64, charp, handle = C.c_uint64, C.c_char_p, C.c_void_p
    api.sq_start.argtypes = [charp, charp, C.c_uint, C.c_uint, u64, u64, u64, charp, u64]
    api.sq_start.restype = handle
    api.sq_stop.argtypes, api.sq_stop.restype = [handle, charp], C.c_bool
    api.sq_close.argtypes, api.sq_close.restype = [handle, C.POINTER(u64)], C.c_int

    def until(limit, cause):
        e = m5.simulate(lock[limit]*period)
        if e.getCause() != cause:
            raise RuntimeError((cause, e.getCause(), e.getCode(), m5.curTick()))
        return e

    until('max_warmup_cycles', 'workbegin')
    lo = m5.curTick()
    m5.stats.reset()
    marks = [int(identity[k], 16) for k in ('pass1_pc', 'row_pc', 'pass2_pc')]
    trace_cap = lock['max_trace_records_per_q']
    h = api.sq_start(s.cpu.path().encode(), s.cpu.dcache.path().encode(), q, arch['commit_width'],
                     *marks, os.fsencode(d/'roi_trace.bin.gz'), trace_cap)
    start = time.monotonic_ns()
    try:
        until('max_roi_cycles', 'workend')
        hi = m5.curTick()
        elapsed = time.monotonic_ns() - start
        cycles, rem = divmod(hi-lo, period)
        assert cycles > 0 and not rem
        save(d/'timing.json', dict(q=q, begin_tick=lo, end_tick=hi, cycles=cycles, ticks_per_cycle=period,
                                  roi_host_ns=elapsed, host_affinity=sorted(os.sched_getaffinity(0)),
                                  gem5_pid=os.getpid(), executable=str(guest), executable_sha256=guest_hash,
                                  guest_argv=guest_argv))
        m5.stats.dump()
        aggregate_saved = bool(h and api.sq_stop(h, os.fsencode(d/'aggregate.csv')))
        e = until('max_output_cycles', 'exiting with last active thread context')
        native = P/'raw/observer/native.bin'
        parity = out.read_bytes() == native.read_bytes()
        save(d/'output_receipt.json', dict(exit_tick=m5.curTick(), guest_returncode=e.getCode(), bytes=out.stat().st_size,
                                           sha256=sha(out), native_sha256=sha(native), native_parity=parity,
                                           aggregate_saved=aggregate_saved))
        assert e.getCode() == 0 and parity and aggregate_saved
    finally:
        if h:
            records = u64()
            status = api.sq_close(h, C.byref(records))
            name = {0:'disabled', 2:'complete', 3:'capped', 4:'io_error'}.get(status, 'unknown')
            save(d/'trace_status.json', dict(status=name, records_compression_accepted=records.value, cap=trace_cap,
                                             optional=True, record_bytes=40))


if __name__ == '__m5_main__':
    main()
