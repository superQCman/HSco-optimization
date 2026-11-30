"""Freeze once before starting; launch sequentially with exclusive per-capacity receipts and no retries."""
import configparser
import gzip
import hashlib
import json
import os
import resource
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

P = Path(__file__).resolve().parents[1]
RUNS = P.parents[1]
R = RUNS.parent
G = RUNS/'20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2'
GEM = G/'build/X86/gem5.fast'
LOCK = P/'ROUND_LOCK.json'

def stamp(): return datetime.now(timezone.utc).isoformat()
def dump(p,obj):
    with p.open('x') as f: json.dump(obj,f,indent=2); f.write('\n')
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def digest(p): return str(p.relative_to(R)),sha(p)

def parked():
    # Read process metadata only, never signal any simulator or other process.
    vec = []
    for d in Path('/proc').iterdir():
        if not d.name.isdecimal(): continue
        try:
            if (d/'comm').read_text().strip() != 'gem5.fast': continue
            fields = dict(line.split(':',1) for line in (d/'status').read_text().splitlines() if ':' in line)
            cmd = (d/'cmdline').read_bytes().split(b'\0')
        except (ProcessLookupError, FileNotFoundError, PermissionError): continue
        if not any(b'cpu-fusion-row-state/raw/P4/direct_sq' in arg for arg in cmd): continue
        vec.append(dict(pid=int(d.name),state=fields['State'].strip(),cpus=fields['Cpus_allowed_list'].strip()))
    vec.sort(key=lambda x:x['pid'])
    assert all(x['state'].startswith(('T','t')) for x in vec), vec
    return vec

def freeze():
    assert not any((P/'raw').glob('sq*'))
    q_order = [23,24,25]; host_cpu = 27; canon = '/walker/cpu/walker'
    assert host_cpu in os.sched_getaffinity(0)
    cfg = json.loads((P/'configs/ARCH.json').read_text())
    base = None
    for q in q_order:
        prof = {**cfg['common'],**cfg['profiles'][f'sq{q}']}
        assert prof.pop('store_queue')==q
        if base is None: base = prof
        else: assert base == prof
    cmds = {str(q):[shutil.which('taskset'),'-c',str(host_cpu),str(GEM),'-d',str(P/'raw'/f'sq{q}'),
                    str(P/'tools/roi.py'),str(q)] for q in q_order}
    pins = sorted([*P.glob('tools/*'),*P.glob('configs/*'),*P.glob('raw/guest/*'),
                   *P.glob('raw/capture/149/*'),P/'raw/capture/capture.log',GEM,
                   R/'P4_CPU_WALKER_ACCEPTANCE_CN.md',
                   RUNS/'20261129-wm-chiplet-cpu-fusion-row-state/tools/factorial.py',
                   RUNS/'20261129-wm-chiplet-cpu-fusion-row-state/tools/markers.py',
                   RUNS/'20261129-wm-chiplet-cpu-fusion-efficiency/tools/capacity_probe_o3.py',
                   RUNS/'20261129-wm-chiplet-joint-calibration/tools/sq_probe.cc',
                   RUNS/'20261127-wm-chiplet-p4-concorde-paper-repro/tools/gem5_replay.py',
                   G/'src/mem/cache/base.cc',G/'src/cpu/o3/lsq.cc',G/'src/cpu/o3/lsq_unit.cc',
                   G/'src/cpu/o3/commit.cc',G/'src/cpu/o3/rename.cc',G/'src/cpu/o3/iew.cc'])
    identity = json.loads((P/'raw/guest/identity.json').read_text())
    dump(LOCK,dict(frozen_at_utc=stamp(), purpose='independent Walker 149 24-row LayerNorm development diagnostic only',
                   selection='third authentic [24,512] native LayerNorm of actual reset plan, seed 149 step 0, chosen before capture',
                   seed=149,case=identity['case'], q_order=q_order, host_cpu=host_cpu, max_starts=3,
                   max_starts_per_q=1, max_concurrent_gem5=1, retry=False, stop_on_any_failure=True,
                   no_other_gem5=True,no_blind=True,no_151_resume=True,guest_argv0=canon,
                   max_host_wall_s_per_q=90,kill_grace_s=5,max_bytes_per_file=32*1024**2,
                   max_trace_records_per_q=600000,trace_record_bytes=40,
                   max_warmup_cycles=2000000,max_roi_cycles=2000000,max_output_cycles=16384,
                   env={'PYTHONDONTWRITEBYTECODE':'1','LC_ALL':'C','TZ':'UTC','OMP_NUM_THREADS':'1'},
                   affinity_151_at_lock=parked(), argv=cmds, sha256=dict(digest(p) for p in pins),
                   timing='workbegin to workend, two full timed passes following two untimed warmups; output syscall after ROI',
                   stall_scope='physical SQ samples, LSQ cache blocked and ROB-head state snapshots, direct commit and reset/dump gem5 counters; no causal attribution',
                   pair_tie_band_pct=1, interpolation='q=24 prediction from q=23,25 in q and 1/q; purely diagnostic on this same development input'))
    with (P/'target_commands.sh').open('x') as f:
        f.write('# Audit only: back-to-back commands as frozen; run through launch.py for no-retry guards and caps.\n')
        f.write(f'cd {shlex.quote(str(P))}\n')
        for q in q_order: f.write(shlex.join(cmds[str(q)])+'\n')

def run():
    l = json.loads(LOCK.read_text())
    assert all(sha(R/p) == h for p,h in l['sha256'].items())
    assert not any((P/'raw').glob('sq*')), 'Attempt exists; automatic rerun is forbidden.'
    assert (l['q_order'],l['host_cpu'],l['max_starts'],l['max_starts_per_q'],l['max_concurrent_gem5']) == ([23,24,25],27,3,1,1)
    def limits():
        maxfile = l['max_bytes_per_file']
        resource.setrlimit(resource.RLIMIT_FSIZE,(maxfile,maxfile))
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    for q in l['q_order']:
        ps = parked(); d = P/'raw'/f'sq{q}'; d.mkdir()
        argv=l['argv'][str(q)]; t0=time.monotonic_ns()
        dump(d/'attempt.json',dict(q=q, started_utc=stamp(), start_monotonic_ns=t0,argv=argv,
                                  cwd=str(P),env_overrides=l['env'],lock_sha256=sha(LOCK),parked_151=ps))
        with (d/'gem5.log').open('xb') as f:
            proc=subprocess.Popen(argv,cwd=P,env=os.environ|l['env'],stdout=f,stderr=subprocess.STDOUT,preexec_fn=limits)
            timedout=False
            try: rc=proc.wait(timeout=l['max_host_wall_s_per_q'])
            except subprocess.TimeoutExpired:
                timedout=True; proc.terminate()
                try: rc=proc.wait(timeout=l['kill_grace_s'])
                except subprocess.TimeoutExpired: proc.kill(); rc=proc.wait()
        end=time.monotonic_ns()
        dump(d/'receipt.json',dict(q=q,pid=proc.pid,ended_utc=stamp(),end_monotonic_ns=end,wall_s=(end-t0)/1e9,
                                   timeout=timedout,returncode=rc,parked_151=parked()))
        assert rc==0 and not timedout, f'q={q} failed; no further starts.'
        m = json.loads((d/'measurement.json').read_text()); assert m['native_parity'] and m['gem5_pid']==proc.pid
        assert m['host_affinity']==[l['host_cpu']] and m['q']==q
        ini=configparser.ConfigParser(interpolation=None,strict=False); ini.read(d/'config.ini')
        assert int(ini['system.cpu']['sqentries'])==q and ini['system.clk_domain']['clock']=='500'
        with gzip.open(d/'roi_trace.bin.gz','rb') as f: assert len(f.read())==m['trace_records']*l['trace_record_bytes']
        print(f'q={q}: {m["cycles"]} ROI cycles, {(end-t0)/1e9:.3f} seconds, {m["trace_records"]} trace records',flush=True)

if __name__=='__main__':
    action,=sys.argv[1:]
    {'freeze':freeze,'run':run}[action]()
