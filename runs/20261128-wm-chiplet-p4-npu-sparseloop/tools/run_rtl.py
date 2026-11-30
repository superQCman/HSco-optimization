"""Build and execute the pinned RTL comparison with bounded commands."""
import argparse
import os
import struct
import subprocess
from pathlib import Path

from common import *

LIBDIR = RUN / "sources/vendor"
VVP = LIBDIR / "iverilog/usr/bin/vvp"
IVL = LIBDIR / "iverilog/usr/bin/iverilog"
MODULES = LIBDIR / "iverilog/usr/lib/x86_64-linux-gnu/ivl"
TILES = RUN / "rtl"
SCRATCH = RUN / "runtime/work"
HARD = LIBDIR / "HardFloat-1/source"
AXI = LIBDIR / "verilog-axi"
ART = RUN / "derived"

class Runner:
    def __init__(self):
        self.budget = read(RUN / "configs/FRAGMENT_BUDGET_LOCK.json")["resources"]
        self.trials = read(RUN / "configs/RTL_TRIALS.json")
        for path, value in self.trials["pins"].items():
            assert sha(ROOT / path) == value, path
        for path, value in read(RUN / "sources/BACKENDS.json")["pins"].items():
            assert sha(RUN / path) == value, path

    def call(self, label, argv, build=False):
        rate = "rtl_builds_max" if build else "separate_rtl_invocations_max"
        out = RAW / ("rtl_builds" if build else "rtl_simulations")
        out.mkdir(exist_ok=True)
        assert len(list(out.glob("*.launch.json"))) < self.budget[rate], rate
        args = list(map(str, argv))
        log = out / f"{label}.log"
        write(out / f"{label}.launch.json", {"argv": args, "cwd": str(RUN), "raw_log": str(log.relative_to(RUN))})
        with log.open("xb") as stream:
            proc = subprocess.run(args, cwd=RUN, stdout=stream, stderr=subprocess.STDOUT)
        write(out / f"{label}.status.json", {"exit": proc.returncode, "sha256": sha(log)})
        print(label, proc.returncode, flush=True)
        if proc.returncode:
            print(log.read_text()[-2800:], flush=True)
        proc.check_returncode()
        return log

    def binaries(self):
        images = {
            "array_token": ("tb_os_reference", [TILES / "os_reference.sv", TILES / "tb_os_reference.sv"]),
            "array_fp32": ("tb_os_reference", [*sorted(p for p in HARD.glob("*.v")),
                             HARD / "RISCV/HardFloat_specialize.v", TILES / "os_reference.sv", TILES / "tb_os_reference.sv"]),
            "dma": ("tb_local_dma", [TILES / "tb_local_dma.sv", *sorted(AXI.glob("*.v"))]),
        }
        output = SCRATCH / "rtl_bin"
        output.mkdir(exist_ok=True)
        for name,(top,sources) in images.items():
            image = output / (name + ".vvp")
            if image.exists():
                continue
            fixed = [f"-P{top}.NUMERICAL=1"] if name == "array_fp32" else []
            attempt = len(list((RAW/"rtl_builds").glob(name + "-*.launch.json")))
            temporary = image.with_suffix(".tmp")
            args = [IVL, "-B", MODULES, "-g2012", "-I", HARD, "-I", HARD / "RISCV", "-s", top,
                    *fixed, "-o", temporary, *sources]
            self.call(f"{name}-{attempt}", args, build=True)
            temporary.rename(image)
        write(ART / "LOCAL_RTL_BINARIES.json", {name:sha(output/(name+".vvp")) for name in images})

    def prepared_casefile(self, family, group):
        spec = self.trials[family][group]
        path = SCRATCH / f"{family}_{group}.txt"
        if family == "array":
            columns = [[v["id"], *v["shape"], v["stall_period"]] for v in spec]
        else:
            columns = [[v["id"], int(v["kind"]=="dma_write"), v["bytes"], v["stall_period"],int(v["real_data"])] for v in spec]
        content = "".join(" ".join(map(str, line)) + "\n" for line in columns)
        with path.open("x") as stream:
            stream.write(content)
        return path

    def execute(self, family, group, image, *extra):
        test = self.prepared_casefile(family, group)
        vvp = SCRATCH / "rtl_bin" / f"{image}.vvp"
        assert sha(vvp) == read(ART / "LOCAL_RTL_BINARIES.json")[image]
        self.call(f"{family}_{group}", [VVP, "-M", MODULES, vvp, f"+cases={test}", *extra])

    def real_value_files(self):
        proof = read(ART / "REAL_TENSOR_IDENTITY.json")
        assert proof["matched_P3_step_zero"] and proof["exact_operator_identity"]
        scratch = SCRATCH / "tail_values"
        keep = [scratch / (x["role"]+".f32") for x in proof["tensor_fingerprints"]]
        for path,item in zip(keep, proof["tensor_fingerprints"]):
            assert sha(path) == item["sha256"], path
        operands = ["a", "b", "bias"]
        payload = b"".join((scratch / f"{name}.f32").read_bytes() for name in operands)
        assert len(payload)==12896
        def hexfile(name, data, width):
            path = scratch / (name + ".memh")
            with path.open("x") as stream:
                for pos in range(0,len(data),width):
                    stream.write(data[pos:pos+width][::-1].hex() + "\n")
            return path
        p = hexfile("dma_input", payload, 32)
        self.execute("dma","real_read","dma",f"+payload_in={p}")
        values = {n:hexfile(n,(scratch / f"{n}.f32").read_bytes(),4) for n in operands}
        result = scratch / "rtl_y.memh"
        self.execute("array","real","array_fp32",*(f"+{n}={p}" for n,p in values.items()),f"+y={result}")
        bits = [int(line,16) for line in result.read_text().splitlines()]
        assert len(bits)==128
        packed = struct.pack("<128I", *bits)
        rtl = struct.unpack("<128f",packed)
        gpu = struct.unpack("<128f",(scratch/"gpu_y.f32").read_bytes())
        max_diff = max(abs(a-b) for a,b in zip(rtl,gpu))
        each = all(abs(a-b) <= .0001 + .0001*abs(b) for a,b in zip(rtl,gpu))
        write(ART / "REAL_NUMERICAL_MATCH.json",
              {"status":"pass" if each else "fail", "count":len(rtl), "max_abs_error":max_diff,
               "atol":1e-4, "rtol":1e-4, "reference_gpu_matches_sha256":sha(scratch/"gpu_y.f32"),
               "rtl_fp32_output_memh_sha256":sha(result), "observed_inputs":relative(ART/"REAL_TENSOR_IDENTITY.json")})
        assert each
        p = hexfile("dma_output",packed,32)
        self.execute("dma","real_write","dma",f"+payload_out={p}")
        print("Same input and output payloads verified. Real FP32 max abs difference",max_diff)

    def dev(self):
        self.real_value_files()
        self.execute("array","control","array_token")
        self.execute("dma","development","dma")
        self.execute("dma","control","dma")

    def holdout(self):
        forecast = ART / "FROZEN_DMA_FORECAST.json"
        assert forecast.is_file()
        self.execute("array","holdout","array_token")
        self.execute("dma","holdout","dma")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["binaries","dev","holdout"])
    a = parser.parse_args()
    if a.step != "binaries":
        assert (ART / "paper_core/PAPER_SCORES.json").is_file(), "score the five official paper experiments before real timing"
    getattr(Runner(), a.step)()

if __name__ == "__main__":
    main()

