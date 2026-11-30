"""Create timing-free macro, byte and register dependences for the new CPU slice."""
import argparse
import subprocess

from cpu_routing import base, old, elf

def qemu():
    base.assert_budget("cpu_functional_",base.read(base.LOCK)["budget"]["cpu"]["functional_starts_max"])
    symbols=elf().with_suffix(".symbols")
    if not symbols.exists():
        with symbols.open("x") as f:
            subprocess.run(["nm","-n",str(elf())],stdout=f,check=True)
    import capture_region
    capture_region.qemu()

def decoder():
    base.assert_budget("cpu_functional_",base.read(base.LOCK)["budget"]["cpu"]["functional_starts_max"])
    if not (base.CONF/"TIMING.json").exists():
        with (base.CONF/"TIMING.json").open("xb") as f:
            f.write((base.CPU/"configs/TIMING.json").read_bytes())
    old.adapter("functional")
    import build_offline_input
    assert "bsr" not in (old.RAW/"disassembly.txt").read_text()
    build_offline_input.prove_bsr_support=lambda trace: {}
    build_offline_input.prep()

def encode():
    import encode_region
    encode_region.main()
    data=base.read(base.OUT/"serial_input_parity.json")[old.NAME]
    assert not data["timed_counts_entering_prediction"]
    print("No timed observations entered",data["body_macros"],data["byte_verified_body_writes"],flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=("qemu","decoder","encode"))
    {"qemu":qemu,"decoder":decoder,"encode":encode}[p.parse_args().command]()
