"""Preregister and spend at most one attempt per q, strictly sequentially on CPU27."""
import configparser
import os
import resource
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from offline import A, G, H, P, R, metrics, read, save, sha, stat_block, verify_manifests

LOCK = P/'ROUND_LOCK.json'
GEM = G/'build/X86/gem5.fast'
PAUSE = H/'environment/PAUSE_RECEIPT.json'
ORDER = [23,24,25]
CPU = 27


def stamp(): return datetime.now(timezone.utc).isoformat()


def parked():
    jobs = []
    for entry in read(PAUSE)['jobs']:
        proc = Path('/proc')/str(entry['pid'])
        st = (proc/'stat').read_text().rsplit(')',1)[-1].split()
        assert st[0] in ('T','t') and st[19] == entry['start_ticks'], (entry,st)
        jobs.append(dict(pid=entry['pid'], role=entry['role'], state=st[0], start_ticks=st[19],
                         affinity=sorted(os.sched_getaffinity(entry['pid']))))
    assert len(jobs) == 5
    return jobs


def freeze():
    assert not LOCK.exists() and not any((P/'raw').glob('sq*'))
    pre = read(P/'derived/preflight.json')
    assert pre['archive']['replay_counts_match_archive'] and pre['archive']['gzip_modes_match']
    assert CPU in os.sched_getaffinity(0)
    cfg = read(A/'configs/ARCH.json')
    profiles = [{**cfg['common'],**cfg['profiles'][f'sq{q}']} for q in ORDER]
    assert [x.pop('store_queue') for x in profiles] == ORDER
    assert profiles[0] == profiles[1] == profiles[2]
    argv = {str(q):[shutil.which('taskset'),'-c',str(CPU),str(GEM),'-d',str(P/'raw'/f'sq{q}'),
                    str(P/'tools/roi.py'),str(q)] for q in ORDER}
    ident = read(A/'raw/guest/identity.json')
    assert sha(A/'raw/guest/walker') == ident['executable_sha256']
    pins = sorted([*P.glob('tools/*'), *P.glob('raw/observer/*'), *P.glob('derived/offline_*'), P/'derived/preflight.json',
                   GEM, *(G/'src'/s for s in ('cpu/o3/lsq.cc','cpu/o3/lsq_unit.cc','cpu/o3/commit.cc',
                                                 'cpu/o3/rename.cc','cpu/o3/iew.cc','mem/cache/base.cc','sim/eventq.hh')),
                   A/'MANIFEST.sha256', A/'ROUND_LOCK.json', A/'configs/ARCH.json',
                   *A.glob('raw/capture/149/*'), A/'raw/guest/walker', A/'raw/guest/identity.json', A/'raw/guest/oracle.bin',
                   A/'derived/summary.json', A/'raw/sq23/roi_trace.bin.gz', *H.glob('closeout/*.csv'),
                   H/'closeout/MANIFEST.json', H/'derived/FORECAST_SEAL.json', PAUSE])
    plan = dict(frozen_at_utc=stamp(), purpose='Single distinct Walker 149 24-row LayerNorm mechanism check, not heldout scoring',
        seed=149, case='s0_e66', q_order=ORDER, host_cpu=CPU, guest_argv0='/walker/cpu/walker',
        max_starts=3, max_starts_per_q=1, max_concurrent_gem5=1, stop_on_failure=True, retry=False,
        no_cuda_or_other_runs=True, protected_151=parked(),
        max_host_wall_s_per_q=90, kill_grace_s=5, max_bytes_per_file=32*1024**2,
        max_trace_records_per_q=16384, trace_record_bytes=40,
        trace='identical tiny optional cap for all q; forced truncation expected; all-cycle C++ independent of prefix status',
        max_warmup_cycles=2000000, max_roi_cycles=2000000, max_output_cycles=16384,
        timing='workbegin after two warmups to workend after two timed passes, then output outside ROI',
        comparisons='Cycle order and 1% tie band (gap divided by slower time); physical credit/SQ, rename and commit/LSQ stalls, accept/receipt; q24 from 1/q and linear-q interpolation; compare residual scale to sealed 151 16→24 gap only, not causal or heldout rescore',
        env={'PYTHONDONTWRITEBYTECODE':'1','PYTHONOPTIMIZE':'0','LC_ALL':'C','TZ':'UTC','OMP_NUM_THREADS':'1'},
        argv=argv, sha256={str(p.relative_to(R)):sha(p) for p in pins})
    save(LOCK, plan)
    with (P/'target_commands.sh').open('x') as f:
        f.write('# Audit only; use tools/launch.py run for checks, spend accounting and caps.\n')
        f.write(f'cd -- {shlex.quote(str(P))}\n')
        for q in ORDER: f.write(shlex.join(argv[str(q)])+'\n')
    print(f'FROZEN {plan["frozen_at_utc"]} {sha(LOCK)}')


def ini(path):
    obj = configparser.ConfigParser(interpolation=None)
    obj.optionxform = str
    assert obj.read(path)
    return {s:dict(obj[s]) for s in obj.sections()}


def diff(a,b):
    assert a.keys()==b.keys()
    return {(s,k) for s in a for k in (a[s].keys() | b[s].keys()) if a[s].get(k) != b[s].get(k)}


def validate(d, q, pid, lock):
    t, g = read(d/'timing.json'), read(d/'output_receipt.json')
    assert (t['q'],t['gem5_pid'],t['host_affinity']) == (q,pid,[CPU])
    assert t['executable_sha256'] == lock['sha256'][str((A/'raw/guest/walker').relative_to(R))]
    assert t['guest_argv'] == [lock['guest_argv0'],'gem5']
    assert g['native_parity'] and g['aggregate_saved'] and g['guest_returncode']==0
    assert t['end_tick'] < g['exit_tick'] <= t['end_tick'] + lock['max_output_cycles']*500
    assert (d/'output.bin').read_bytes() == (P/'raw/observer/native.bin').read_bytes()
    cfg = ini(d/'config.ini')
    changes = {('system.cpu.workload','cwd'),('system.cpu.workload','output')}
    if q != ORDER[0]: changes.add(('system.cpu','SQEntries'))
    assert diff(ini(A/'raw/sq23/config.ini'),cfg) == changes
    assert cfg['system.cpu']['SQEntries'] == str(q) and cfg['system.clk_domain']['clock'] == '500'
    assert cfg['system.cpu.workload']['executable'] == t['executable']
    assert cfg['system.cpu.workload']['cmd'].split() == t['guest_argv']
    assert cfg['system.cpu.workload']['output'] == str(d/'output.bin')
    s = stat_block(d/'stats.txt')[0]
    val = lambda k:int(s[k])
    assert (val('finalTick'),val('simTicks'),val('system.cpu.numCycles')) == (t['end_tick'],500*t['cycles'],t['cycles'])
    a = metrics(d/'aggregate.csv')
    assert a['aggregate_errors'] == 0 and a['event.B'] == 1
    assert (a['begin_tick'], a['end_tick'], a['last_sample_tick'], a['samples'], a['event.Q']) == (
        t['begin_tick'],t['end_tick'],t['end_tick'],t['cycles'],t['cycles'])
    for m in ('occupied','writeback_eligible','free_credit'):
        assert sum(a[f'{m}.{i}'] for i in range(q+1)) == t['cycles']
    assert all(a[f'occupied.{i}']==a[f'free_credit.{q-i}'] for i in range(q+1))
    assert a['sq_full'] == a['free_credit.0'] and a['zero_retire'] == a['retired.0']
    w = int(cfg['system.cpu']['commitWidth'])
    assert sum(a[f'retired.{i}'] for i in range(w+1)) == t['cycles']
    assert sum(i*a[f'retired.{i}'] for i in range(w+1)) == a['event.C'] + a['event.R'] == val('simOps')
    for i in range(1,w+1): assert a[f'retired.{i}'] == val(f'system.cpu.commit.numCommittedDist::{i}')
    idle = t['cycles'] - val('system.cpu.commit.numCommittedDist::total')
    assert idle >= 0 and a['retired.0'] == val('system.cpu.commit.numCommittedDist::0') + idle
    assert a['event.H'] + a['event.M'] == a['matched'] + a['pending_at_roi_end']
    assert a['event.A'] == a['matched'] + a['receipt_without_roi_accept']
    assert a['latency.H.count'] + a['latency.M.count'] == a['matched']
    assert len([k for k in a if k.startswith('marker.')])==50
    if q == 23:
        old = read(P/'derived/preflight.json')['archive']
        assert (t['begin_tick'],t['end_tick'],t['cycles']) == (old['archived_roi_begin'],old['archived_roi_end'],old['archived_roi_cycles'])
    return t['cycles']


def run():
    lock = read(LOCK)
    assert (lock['q_order'], lock['host_cpu'], lock['max_starts'], lock['max_starts_per_q'], lock['max_concurrent_gem5']) == (ORDER,CPU,3,1,1)
    assert all(sha(R/p) == h for p,h in lock['sha256'].items())
    assert not any((P/'raw').glob('sq*')), 'An attempt exists. Automatic retry is forbidden.'
    def limits():
        maxfile = lock['max_bytes_per_file']
        resource.setrlimit(resource.RLIMIT_FSIZE,(maxfile,maxfile))
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    (P/'raw'/'started').mkdir() # exclusive round reservation; even simultaneous invocations cannot race
    for q in ORDER:
        ps = parked()
        d = P/'raw'/f'sq{q}'; d.mkdir()
        argv = lock['argv'][str(q)]
        t0, start = time.monotonic_ns(), stamp()
        save(d/'attempt.json', dict(q=q, argv=argv, cwd=str(P), env_overrides=lock['env'], lock_sha256=sha(LOCK),
                                    started_utc=start, start_monotonic_ns=t0, parked_151=ps))
        print(f'CPU27 START q={q} {start}', flush=True)
        with (d/'gem5.log').open('xb') as f:
            proc = subprocess.Popen(argv, cwd=P, env=os.environ|lock['env'], stdout=f, stderr=subprocess.STDOUT, preexec_fn=limits)
            timed_out = False
            try: rc = proc.wait(timeout=lock['max_host_wall_s_per_q'])
            except subprocess.TimeoutExpired:
                timed_out = True
                proc.terminate()
                try: rc = proc.wait(timeout=lock['kill_grace_s'])
                except subprocess.TimeoutExpired: proc.kill(); rc = proc.wait()
        t1, done = time.monotonic_ns(), stamp()
        print(f'CPU27 DONE q={q} {done} rc={rc} wall={(t1-t0)/1e9:.3f}s', flush=True)
        save(d/'receipt.json', dict(q=q,pid=proc.pid,ended_utc=done,end_monotonic_ns=t1,wall_s=(t1-t0)/1e9,
                                    timeout=timed_out,returncode=rc,parked_151=parked()))
        assert rc == 0 and not timed_out, f'q={q} failed; no further starts.'
        print(f'q={q}: {validate(d,q,proc.pid,lock)} verified ROI cycles', flush=True)
    print(f'CPU27 RELEASE {stamp()}', flush=True)
    print(f'Read-only source manifests still match: {verify_manifests()}', flush=True)


if __name__ == '__main__':
    action, = sys.argv[1:]
    {'freeze':freeze,'run':run}[action]()
