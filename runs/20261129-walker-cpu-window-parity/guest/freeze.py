"""Freeze endpoint, pre-run parity input, budgets and ordered marker plan."""
import hashlib
import json
from pathlib import Path
import sys

F=Path(__file__).resolve().parent
RUNS=F.parents[1]
R=RUNS.parent
B=F/'build'; P=F/'native'


def main():
    core=int(sys.argv[1]); assert core in (27,28)
    s=json.loads((B/'manifest.json').read_bytes()); stop=s['declared_last_event']; assert stop==221
    calls=RUNS/'20261129-wm-chiplet-shared-path-validation/raw/P2/walker_119/aten_calls.jsonl'
    mark=[]
    def emit(k,i):mark.append(['workend' if k else 'workbegin',i])
    for e in s['module_isolation_events']:
        emit(0,5000+e);emit(1,5000+e)
    emit(0,0);cpu=1000;emit(0,cpu)
    snaps={int(k.split(':')[1]) for k in s['verification_keys'] if k.startswith('2:')}|{46,58,76,105,135,164,176,198,201,202,217,219}
    with calls.open() as f:
        for e in range(stop+1):
            row=json.loads(next(f));assert row['event_id']==e
            matrix=row['name']=='aten.addmm.default'
            if matrix or e in snaps:
                emit(1,cpu)
                if matrix:emit(0,2000+e);emit(1,2000+e)
                if e!=stop:cpu=1000+e+1;emit(0,cpu)
    emit(1,0)
    lock={'kind':'development only; one continuous guest, a compiled recorded schedule not a two-step controller',
          'seed':119,'SQ':32,'clock_hz':2_000_000_000,'cpu_pin':core,'max_simulator_processes':1,
          'host_timeout_s':296,'post_TERM_kill_delay_s':3,'global_tick_cap':10**12,
          'ELF_file_cap_bytes':32<<20,'mailbox_file_cap_bytes':16<<20,'diagnostic_payload_sample_cap':256,
          'guest_order':'independent module ROI, then continuous source events 0..221; no stats resets',
          'earliest_unanchored_mailbox_event':65,'last_planned_event':stop,
          'comparisons':{'rng_atol':2e-6,'rng_rtol':2e-6,'old_cpu_and_requests_atol':2e-5,'old_cpu_and_requests_rtol':1e-4,
                         'event65_full_activation_vs_independent_reference_atol':2e-5,'event65_full_activation_vs_independent_reference_rtol':1e-4,
                         'native_vs_gem5':'exact emitted bytes, full e65 activation, others evenly spaced samples'},'marks':mark}
    elf=B/'walker119'; mailbox=P/'mailbox.bin'
    assert elf.stat().st_size<=lock['ELF_file_cap_bytes'] and mailbox.stat().st_size<=lock['mailbox_file_cap_bytes']
    lk=F/'DEV_LOCK.json';lk.open('x').write(json.dumps(lock,indent=2)+'\n')
    gem=RUNS/'20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2/build/X86/gem5.fast'
    a=RUNS/'20261129-wm-chiplet-shared-path-validation/configs/CPU_QUEUE_ARCHITECTURES.json'
    deps=[lk,elf,mailbox,gem,a,calls,B/'manifest.json',B/'payload.S',B/'payload.inc',B/'rng_guest.inc',B/'expected.zip',
          P/'replay.bin',P/'replay.tsc',P/'broker.json',F/'backend.cc',F/'stage.py',F/'broker.py',F/'broker.c',F/'sq32.py',
          F/'freeze.py',F/'run.sh',F/'verify.py',F.parent/'rng/walker_rng.cpp',F.parent/'selection/walker_topk.py',
          RUNS/'20261129-walker-cpu-window-admission/functional/start.S',
          RUNS/'20261128-wm-chiplet-p4-concorde-speed-scale/tools/gem5_speed_roi.py']
    with (F/'PRE_RUN.sha256').open('x') as f:
        for p in deps:
            f.write(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p}\n')
    print('frozen',len(mark),'work markers;',elf.stat().st_size,'ELF bytes;',mailbox.stat().st_size,'mailbox bytes')


if __name__=='__main__':main()
