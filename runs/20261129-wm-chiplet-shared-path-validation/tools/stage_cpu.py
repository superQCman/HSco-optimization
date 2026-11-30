"""Construct the exact CPU-region guest from real op2082 tensors."""
import argparse
import struct
import subprocess

from base import *

OLD_CPU=CPU/"sources"
P=RAW/"P4"
NAME="walker_mul_slice"
ROWS,COLS=16,101
OUTPUT_B=ROWS*COLS*4

def stage():
    dest=RAW/"P2/same_trajectory_operands"
    source=read(dest/"identity.json")
    spec=read(LOCK)["cpu"]["primary_holdout"]
    key=str(spec["logical_event"])
    resident=source["tensors"][key]
    assert source["exact_prefix"]["bitwise_rollout_match"] and resident["name"]==spec["operator"]
    sizes=[(512,101),(101,),(512,101)]
    bodies=[]
    for row,shape in zip(resident["tensors"],sizes):
        p=dest/row["file"]
        assert sha(p)==row["sha256"] and row["shape"]==list(shape)
        bodies.append(p.read_bytes())
    left,weights,output=bodies
    keep={"left":left[:OUTPUT_B],"right":weights,"oracle":output[:OUTPUT_B]}
    for name,data in keep.items():
        with (P/f"{name}.bin").open("xb") as f:
            f.write(data)
    ord_left=struct.unpack(f"<{ROWS*COLS}f",keep["left"])
    ord_rhs=struct.unpack(f"<{COLS}f",keep["right"])
    exact=struct.pack(f"<{ROWS*COLS}f",*(v*ord_rhs[i%COLS] for i,v in enumerate(ord_left)))
    assert exact==keep["oracle"],"actual candidate arithmetic is not bitwise FP32 multiply"
    replacements={
      "roi_x86.S": (OLD_CPU/"roi_x86.S").read_text().replace("mov $2056, %esi","mov $OUTPUT_BYTES, %esi"),
      "native_clock.c":(OLD_CPU/"native_clock.c").read_text().replace("514","OUTPUT_ELEMS"),
      "operands.S":f'''.section .rodata
.balign 64
.global left_operand, right_operand
left_operand:
    .incbin "{P}/left.bin"
.balign 64
right_operand:
    .incbin "{P}/right.bin"
.section .note.GNU-stack,"",@progbits
'''}
    for name,data in replacements.items():
        with (WORK/name).open("x") as f:
            f.write(data)
    # Read-only decoder and immutable classifier from the already verified x86 path.
    for name in ("offline_decode.so","offline_gem5_objects.py"):
        with (RUN/"tools"/name).open("xb") as f:
            f.write((CPU/"tools"/name).read_bytes())
    (P/"guests").mkdir()
    write(P/"real_roi_provenance.json",{"source_ir":sha(LOGIC),"operand_manifest_sha256":sha(dest/"identity.json"),
          "archived_operand_hashes_matched":True,"source_operator":spec["operator"],"source_seed":106,"event":int(key),
          "row_extent":[0,ROWS],"rows_present":512,"columns":COLS,
          "left_and_rhs_scope":"Exact saved FP32 tensors. Selected complete rows, original broadcast axis.",
          "window_scope":"Static portable SSE2 CPU implementation of those exact rows. Four warm and four timed calls; retained FP32 arithmetic.",
          "float_output_identity":"Original common-FP32 GPU output bitwise equals independently reconstructed IEEE round-to-float multiplication.",
          "input_hashes":pins([P/f"{name}.bin" for name in keep])})
    config=read(CPU/"configs/ARCHITECTURES.json")
    config["profiles"]={f"sq{q}":{**config["profiles"]["xeon_proxy"],"store_queue":q} for q in read(LOCK)["cpu"]["configurations"]}
    write(CONF/"CPU_QUEUE_ARCHITECTURES.json",config)
    write(CONF/"OFFLINE_DECODE_LOCK.json",{"maximum":{"decoder_only_host_processes":3,"output_bytes":25000000}})
    print("Real op2082 arithmetic check",ROWS,COLS,sha(P/"oracle.bin"),flush=True)

def build():
    spec=read(LOCK)["cpu"]["primary_holdout"]
    assert_budget("build_cpu_guest",read(LOCK)["budget"]["cpu"]["guest_builds_max"])
    cmd=["gcc","-O2","-march=x86-64","-fno-tree-vectorize","-fno-stack-protector","-fno-pie",
         "-static","-nostdlib","-no-pie","-Wl,--build-id=none",
         f'-DREGION_CALLS={spec["timed_calls"]}',f'-DWARM_CALLS={spec["warm_calls"]}',
         f'-DNATIVE_BATCHES={read(LOCK)["cpu"]["native_batches"]}',"-DNATIVE_WARM_BATCHES=5",
         f"-DOUTPUT_BYTES={OUTPUT_B}",f"-DOUTPUT_ELEMS={ROWS*COLS}","-o",str(P/"guests"/NAME),
         *map(str,(WORK/"roi_x86.S",WORK/"operands.S",RUN/"tools/cpu_guest.c",WORK/"native_clock.c"))]
    print(cmd,flush=True)
    subprocess.run(cmd,check=True)
    native=subprocess.run([str(P/"guests"/NAME)],check=True,capture_output=True)
    expected=(P/"oracle.bin").read_bytes()
    assert native.stdout==expected and not native.stderr
    with (P/"guest_output.bin").open("xb") as f:
        f.write(native.stdout)
    with (P/"disassembly.txt").open("x") as f:
        subprocess.run(["objdump","-dw","-Mintel",str(P/"guests"/NAME)],stdout=f,text=True,check=True)
    write(OUT/"arithmetic_parity.json",{"elf_sha256":sha(P/"guests"/NAME),
        "region_output_sha256":sha(P/"guest_output.bin"),"bitwise_matches_actual_operator_slice":True,
        "compiler":subprocess.check_output(["gcc","-dumpfullversion"],text=True).strip()})
    print("Identical captured and native outputs",len(expected),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("phase",choices=("stage","build"))
    {"stage":stage,"build":build}[p.parse_args().phase]()
