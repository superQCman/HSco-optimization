"""Continuous SQ32 / 2 GHz, real guest markers; journal survives hard caps."""
import json
from pathlib import Path
import sys
from time import perf_counter_ns

import m5
from m5.objects import Root

F=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(F.parents[1]/'20261128-wm-chiplet-p4-concorde-speed-scale/tools'))
from gem5_speed_roi import branch_predictor, build_o3


def main():
    architecture,guest,mailbox=sys.argv[1:]
    cfg=json.loads(Path(architecture).read_bytes())
    lock=json.loads((F/'DEV_LOCK.json').read_bytes())
    arch={**cfg['common'],**cfg['profiles']['sq32']}
    assert arch['store_queue']==lock['SQ']==32 and cfg['clock_hz']==lock['clock_hz']==2_000_000_000
    system=build_o3(arch,cfg,guest)
    assert int(system.cpu.SQEntries)==32
    system.cpu.branchPred=branch_predictor(arch['predictor'],cfg['bp_inst_shift'])
    proc=system.cpu.workload[0]
    proc.executable=guest;proc.cmd=[guest,'gem5'];proc.input=mailbox
    out=Path(m5.options.outdir).resolve();proc.output=str(out/'stdout.bin')
    root=Root(full_system=False,system=system)
    m5.instantiate()
    assert m5.curTick()==0
    ordered=[tuple(pair) for pair in lock['marks']]
    start=perf_counter_ns();last_tick=0
    with (out/'clock.jsonl').open('x',buffering=1) as f:
        for wanted in ordered+[None]:
            remaining=lock['global_tick_cap']-m5.curTick()
            assert remaining>0
            evt=m5.simulate(remaining);tick=m5.curTick()
            pair=evt.getCause(),evt.getCode()
            record={'kind':pair[0],'id':pair[1],'tick':tick,'scope_s':(perf_counter_ns()-start)/1e9}
            f.write(json.dumps(record,separators=(',',':'))+'\n')
            print(pair[0],pair[1],tick,record['scope_s'],flush=True)
            assert tick>=last_tick;last_tick=tick
            if wanted is None:
                assert pair[1]==0 and 'exiting with last active thread context' in pair[0],pair
            else:
                assert pair==wanted,(pair,wanted)
    (out/'exit.json').write_text(json.dumps({'measure_start_ps':0,'exit_ps':last_tick,
        'final_host_s':(perf_counter_ns()-start)/1e9,'config':arch,'period_ps':500,
        'simulator_invocations':1,'cpu':'SSE2 freestanding, frozen trace schedule, request-driven native service reply replay'},indent=2)+'\n')


if __name__=='__m5_main__':main()
