"""Run using /usr/bin/python3 (3.8). Mock simulator events; never starts gem5."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

P = Path(__file__).resolve().parents[1]
R = P.parents[2]
A = P.parents[1]/'20261129-walker-cpu-window-admission/probe'
assert sys.version_info[:2] == (3, 8)

class Obj:
    def __init__(self, *args, **attrs):
        self.__dict__.update(attrs)
    def __getattr__(self, name):
        if name.startswith('__'): raise AttributeError(name)
        x = Obj()
        setattr(self, name, x)
        return x
    def __call__(self, *args, **kwargs): return Obj()
    def path(self): return 'fake.object'

class CPU(Obj):
    def __setattr__(self, name, value):
        super().__setattr__(name, [value] if name == 'workload' else value)
    def createInterruptController(self):
        self.interrupts = [Obj()]


def binary_check():
    lock = json.loads((P/'ROUND_LOCK.json').read_text())
    gem = R/next(p for p in lock['sha256'] if p.endswith('/build/X86/gem5.fast'))
    so = P/'raw/observer/sq_probe.so'
    assert 'libpython3.8.so.1.0' in subprocess.check_output(['readelf','-d',gem],text=True)
    def syms(p, mode):
        return {r.split()[-1].split('@')[0] for r in subprocess.check_output(['nm','-D',mode,p],text=True).splitlines() if r.strip()}
    needed = {x for x in syms(so,'--undefined-only') if '4gem5' in x}
    assert needed and needed <= syms(gem,'--defined-only')
    assert {'sq_start','sq_stop','sq_close'} <= syms(so,'--defined-only')
    print('gem5 links libpython3.8; all {} observer gem5 ELF imports and three C entry points accounted for (not dlopen)'.format(len(needed)))


def control_path(tmp):
    m5 = ModuleType('m5')
    objects = ModuleType('m5.objects')
    objects.__getattr__ = lambda k: CPU if k == 'X86O3CPU' else Obj if not k.startswith('__') else None
    objects.SEWorkload = SimpleNamespace(init_compatible=Obj)
    sys.modules.update({'m5':m5, 'm5.objects':objects})
    src = P/'tools/roi.py'
    m = {'__name__':'mock_38', '__file__':str(src)}
    exec(compile(src.read_bytes(), str(src), 'exec'), m)
    guest = A/'raw/guest/walker'
    try:
        m['sha'](guest)
    except AttributeError as e:
        assert 'file_digest' in str(e)
    else:
        raise AssertionError('frozen startup error not reproduced')
    print('Frozen source reproduced file_digest error under {}'.format(sys.version.split()[0]))
    fix = subprocess.check_output(['patch','--silent','--output=-',src,P/'tools/roi-python38.patch'])
    exec(compile(fix, str(src), 'exec'), m)
    assert m['sha'](guest) == m['read'](A/'raw/guest/identity.json')['executable_sha256']
    sys.argv[1:] = ['23']
    native = (P/'raw/observer/native.bin').read_bytes()
    observed = []
    class CFunc:
        def __init__(self, fn): self.fn = fn
        def __call__(self, *args): return self.fn(*args)
    for status, expected in [(3,'capped'),(4,'io_error'),(0,'disabled')]:
        root = tmp/expected
        d = root/'raw/sq23'; d.mkdir(parents=True)
        (d/'attempt.json').touch()
        (root/'raw/observer').mkdir()
        (root/'raw/observer/native.bin').write_bytes(native)
        (root/'ROUND_LOCK.json').write_bytes((P/'ROUND_LOCK.json').read_bytes())
        m5.options = Obj(outdir=str(d))
        changes = []
        now = [0]
        def mark(new): changes.append(new)
        def stop(h, out):
            assert (d/'timing.json').is_file() and not (d/'output.bin').exists()
            assert changes[-1] == 'dump'
            Path(os.fsdecode(out)).write_text('metric,value\nsamples,8\n')
            mark('stop')
            return True
        def close(h, n):
            assert (d/'output_receipt.json').is_file() and changes[-1] == 'guest-exit'
            n._obj.value = 16384 if status == 3 else 0
            mark('trace-close')
            return status
        def simulate(limit):
            if now[0] == 0:
                assert changes[-1] == 'instantiate'; cause = 'workbegin'; now[0] = 10000
            elif now[0] == 10000:
                assert changes[-1] == 'probe-start'; cause = 'workend'; now[0] = 14000
            else:
                assert changes[-1] == 'stop'; cause = 'exiting with last active thread context'; now[0] = 15000
                assert m5.root.system.cpu.workload[0].cmd == ['/walker/cpu/walker','gem5']
                assert m5.root.system.cpu.workload[0].executable == str(guest)
                assert m5.root.system.cpu.workload[0].output == str(d/'output.bin')
                (d/'output.bin').write_bytes(native)  # simulated write; not gem5 output
                mark('guest-exit')
            return SimpleNamespace(getCause=lambda:cause, getCode=lambda:0)
        api = SimpleNamespace(sq_start=CFunc(lambda *_: mark('probe-start') or 1), sq_stop=CFunc(stop), sq_close=CFunc(close))
        m['C'].CDLL = lambda _:api
        m['os'].sched_getaffinity = lambda _:{27}
        m['P'] = root
        m5.instantiate = lambda:mark('instantiate')
        m5.simulate = simulate
        m5.curTick = lambda:now[0]
        m5.stats = SimpleNamespace(reset=lambda:mark('reset'),dump=lambda:mark('dump'))
        m['Root'] = lambda **kw: setattr(m5,'root',Obj(**kw)) or m5.root
        m['main']()
        assert changes == ['instantiate','reset','probe-start','dump','stop','guest-exit','trace-close']
        timing = m['read'](d/'timing.json')
        assert (timing['begin_tick'],timing['end_tick'],timing['cycles']) == (10000,14000,8)
        assert m['read'](d/'trace_status.json')['status'] == expected
        assert m['read'](d/'output_receipt.json')['native_parity']
        assert (d/'output.bin').read_bytes() == native
        observed.append(expected)
    print('Patched roi.py plus actual ARCH builder exercised under Python 3.8 with m5/ctypes mocks:', ', '.join(observed))
    print('Every mock saved timing, stats call, aggregate handoff and separately validated guest-output receipt before optional trace finalization')


if __name__ == '__main__':
    binary_check()
    with tempfile.TemporaryDirectory(dir=P/'derived') as d:
        control_path(Path(d))
