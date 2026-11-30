"""Freeze or run the separate checkpoint-style ISA/stochastic smoke."""
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter_ns

F=Path(__file__).resolve().parent; G=F.parent; R=F.parents[2]


def freeze():
    manifest=json.loads((G/'build/manifest.json').read_bytes())
    phase=[('workbegin',9900),('workend',9900),('workbegin',9000)]
    for mark in (1010,1036,1047,2065,1066):
        phase.extend((('workbegin',mark),('workend',mark)))
    phase.append(('workend',9000))
    for mark in [5000+i for i in manifest['module_isolation_events']]+[9187]:
        phase.extend((('workbegin',mark),('workend',mark)))
    m={'role':'one necessary post-failure ISA and checkpoint-transition smoke, not a continuous Walker window rerun',
        'seed':119,'cpu_pin':28,'sq':32,'clock_hz':2000000000,'term_s':42,'kill_after_s':2,
        'tick_cap':100000000000,'new_simulator_process_cap':1,
        'inputs':'archived NPU returns e9/e28; guest-derived latent then first RNG and actual e65 request; native substitute e65 return then e69 request; no archived CPU outputs, samples or indices in chain',
        'module_cases':'real selected topk scores held separately, actual noise samplers seed119 offset/shape; fixed REX.W ISA test words',
        'pass':'all emitted bytes identical except legacy CVTSI2SSq three high-word results; correct conversion exact; e65 and e69 identical to native including full e65 and source-derived independent comparison; exact selected topk indices/values and permutations',
        'marks':phase}
    (F/'LOCK.json').open('x').write(json.dumps(m,indent=2)+'\n')
    paths=[F/'LOCK.json',F/'control.py',F/'run.sh',F/'probe.cc',F/'verify.py',F/'build/rng_guest.inc',F/'build/probe',
           G/'build/payload.inc',G/'build/payload.S',G/'build/manifest.json',G/'build/expected.zip',
           G/'native/mailbox.bin',F/'native.bin',F/'native.tsc',G/'backend.cc',G/'sq32/console.log',
           R/'20261129-wm-chiplet-shared-path-validation/configs/CPU_QUEUE_ARCHITECTURES.json',
           R/'20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2/build/X86/gem5.fast']
    (F/'PRE_RUN.sha256').open('x').write(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+str(p)+'\n' for p in paths))


def sim():
    import m5
    from m5.objects import Root
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(R/'20261128-wm-chiplet-p4-concorde-speed-scale/tools'))
    from gem5_speed_roi import branch_predictor,build_o3
    arch,elf,mail=sys.argv[1:]; cfg=json.loads(Path(arch).read_bytes());m=json.loads((F/'LOCK.json').read_bytes())
    p={**cfg['common'],**cfg['profiles']['sq32']}; assert p['store_queue']==m['sq']==32 and cfg['clock_hz']==m['clock_hz']
    system=build_o3(p,cfg,elf); assert int(system.cpu.SQEntries)==32
    system.cpu.branchPred=branch_predictor(p['predictor'],cfg['bp_inst_shift']); proc=system.cpu.workload[0]
    proc.executable=elf;proc.cmd=[elf,'gem5'];proc.input=mail;out=Path(m5.options.outdir).resolve();proc.output=str(out/'stdout.bin')
    root=Root(full_system=False,system=system);m5.instantiate(); start=perf_counter_ns()
    with (out/'clock.jsonl').open('x',buffering=1) as f:
        for want in m['marks']+[None]:
            limit=m['tick_cap']-m5.curTick();assert limit>0
            event=m5.simulate(limit);cause,code=event.getCause(),event.getCode()
            record={'kind':cause,'id':code,'tick':m5.curTick(),'scope_s':(perf_counter_ns()-start)/1e9}
            f.write(json.dumps(record)+'\n');print(record,flush=True)
            if want is not None:assert [cause,code]==want,([cause,code],want)
            else:assert 'exiting with last active thread context' in cause and code==0,(cause,code)
    (out/'exit.json').write_text(json.dumps(record,indent=2)+'\n')


if __name__=='__main__':freeze()
if __name__=='__m5_main__':sim()
