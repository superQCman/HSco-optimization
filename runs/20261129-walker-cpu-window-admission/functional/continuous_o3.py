"""Single SQ32 continuous process, identified work markers, no stat resets or run-ahead."""
import json
from pathlib import Path
import sys
from time import perf_counter_ns

import m5
from m5.objects import Root

F = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0,str(F.parent.parent/'20261128-wm-chiplet-p4-concorde-speed-scale/tools'))
from gem5_speed_roi import branch_predictor, build_o3


def main():
    architecture, guest = sys.argv[1:]
    cfg = json.loads(Path(architecture).read_bytes())
    lock = json.loads((F/'PILOT_LOCK.json').read_bytes())
    sq = lock['measurement']['SQ']
    arch = {**cfg['common'], **cfg['profiles'][f'sq{sq}']}
    assert sq == arch['store_queue'] == 32 and cfg['clock_hz'] == lock['measurement']['CPU_clock_Hz']
    system = build_o3(arch, cfg, guest)
    assert int(system.cpu.SQEntries) == sq
    system.cpu.branchPred = branch_predictor(arch['predictor'],cfg['bp_inst_shift'])
    proc = system.cpu.workload[0]
    proc.executable = guest
    proc.cmd = [guest, 'gem5']
    out = Path(m5.options.outdir).resolve()
    proc.output = str(out/'stdout.bin')
    root = Root(full_system=False,system=system)
    m5.instantiate()
    order = [('workbegin',0)] + [(k,i) for i in range(1,12) for k in ('workbegin','workend')]
    order += [('workend',0),('workbegin',12),('workend',12)]
    marks = []
    wall_beg = perf_counter_ns()
    for kind, number in order:
        e = m5.simulate()
        pair = e.getCause(),e.getCode()
        assert pair == (kind,number), (number,kind,pair)
        marks.append({'kind':kind,'id':number,'tick':m5.curTick(),'host_perf_counter_ns':perf_counter_ns()})
        print(kind,number,m5.curTick(),flush=True)
    e = m5.simulate()
    assert e.getCode()==0 and 'exiting with last active thread context' in e.getCause(), (e.getCode(),e.getCause())
    period, remainder = divmod(10**12,cfg['clock_hz'])
    assert not remainder
    with (out/'clock.json').open('x') as stream:
        json.dump({'sq':sq,'clock_hz':cfg['clock_hz'],'period_ticks':period,'startup_tick':0,
                   'exit_tick':m5.curTick(),'exit_cause':e.getCause(),'simulation_host_ns':perf_counter_ns()-wall_beg,
                   'markers':marks,'architecture':arch},stream,indent=2)


if __name__ == '__m5_main__':
    main()
