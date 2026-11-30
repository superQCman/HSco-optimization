"""Link the pinned upstream implementations to captured FP32 rows and verify both oracles."""
import math
import struct
import tarfile
from paths import *

def common():
    hdr = WORK/"include"
    hdr.mkdir()
    arc = TRI/"sources/pytorch_2_7_1_headers.tar.gz"
    with tarfile.open(arc,"r:gz") as tar:
        entries=tar.getmembers()
        assert sum(m.size for m in entries)<36*1024**2 and all((m.isfile() or m.isdir()) and not Path(m.name).is_absolute() and ".." not in Path(m.name).parts for m in entries)
        tar.extractall(hdr)
    args=["g++","-std=gnu++17","-O3","-march=x86-64","-mtune=generic","-mno-avx","-ffp-contract=off",
          "-fno-math-errno","-fno-tree-loop-distribute-patterns","-ffunction-sections","-fdata-sections",
          "-fno-stack-protector","-fno-pie","-mstringop-strategy=byte_loop","-DNDEBUG","-Wno-psabi",
          "-fno-threadsafe-statics","-fno-exceptions","-fno-rtti","-DCPU_CAPABILITY=DEFAULT","-DCPU_CAPABILITY_DEFAULT",
          "-I"+str(hdr),"-c",TRI/"sources/aten_fp32_row.cpp","-o",WORK/"aten.o"]
    call(args)
    init=call(["objdump","-dr","--section=.text.startup._GLOBAL__sub_I_layernorm_row",WORK/"aten.o"],capture_output=True,text=True).stdout
    assert "_ZNSt8ios_base4InitC1Ev" in init and "_ZNSt8ios_base4InitD1Ev" in init and "__cxa_atexit" in init
    (RAW/"unused_aten_init.txt").write_text(init)
    call(["objcopy","--remove-section=.init_array",WORK/"aten.o"])
    (WORK/"roi.S").write_text((TRI/"sources/roi_x86.S").read_text().replace("mov $2056, %esi","mov $OUTPUT_BYTES, %esi"))
    (WORK/"native.c").write_text((TRI/"sources/native_clock.c").read_text().replace("514","OUTPUT_ELEMS"))
    orig=(SHARED/"tools/cpu_guest.c").read_text()
    assert orig.count("16 * 101")==1 and orig.count("row < 16")==1
    (WORK/"mul.c").write_text(orig.replace("16 * 101","ROWS * 101").replace("row < 16","row < ROWS"))
    (CONF/"TIMING.json").write_bytes((TRI/"configs/TIMING.json").read_bytes())
    save(CONF/"OFFLINE_DECODE_LOCK.json",{"maximum":{"decoder_only_host_processes":9,"output_bytes":24000000}})

def floats(bs):
    return list(v[0] for v in struct.iter_unpack("<f",bs))

def guest(name):
    case=CASES[name]
    folder=RAW/name
    folder.mkdir()
    work=WORK/name
    work.mkdir()
    dst=OUT/name
    dst.mkdir()
    origin=RUN/"raw/P2"/str(case["seed"])
    cap=read(origin/"identity.json")
    assert cap["prefix"]["bitwise_rollout_match"] and cap["prefix"]["pass"]
    records=cap["tensors"][name]["records"]
    operands=[origin/z["name"] for z in records]
    assert all(sha(p)==item["sha256"] for p,item in zip(operands,records))
    n=case["rows"]
    ln=case["family"]=="layernorm"
    output_count=n*(514 if ln else 101)
    labels=["input_rows","gamma","beta"] if ln else ["left_operand","right_operand"]
    asm=[".section .rodata"]
    for label,p in zip(labels,operands):
        asm.extend([".balign 64",f".global {label}",label+":",f'.incbin "{p}"'])
    asm.append('.section .note.GNU-stack,"",@progbits')
    (work/"operands.S").write_text("\n".join(asm)+"\n")
    guestdir=folder/"guests"
    guestdir.mkdir()
    elf=guestdir/name
    defs=[f"-DROWS={n}",f"-DOUTPUT_ELEMS={output_count}",f"-DOUTPUT_BYTES={output_count*4}",
          f"-DWARM_CALLS={LOCK['warm_calls']}",f"-DREGION_CALLS={LOCK['timed_calls']}",
          f"-DNATIVE_BATCHES={LOCK['budget']['native_timing_batches_per_case']}","-DNATIVE_WARM_BATCHES=5"]
    ccflags=["-march=x86-64","-fno-stack-protector","-fno-pie",*defs]
    call(["gcc","-O2",*ccflags,"-c",WORK/"native.c","-o",work/"native.o"])
    prog=["g++","-O3","-ffp-contract=off","-fno-exceptions","-fno-rtti","-fno-threadsafe-statics"] if ln else ["gcc","-O2","-fno-tree-vectorize"]
    source=[RUN/"tools/layernorm_rows.cpp",WORK/"aten.o"] if ln else [WORK/"mul.c"]
    call([*prog,*ccflags,"-static","-nostdlib","-no-pie","-Wl,--gc-sections","-Wl,--build-id=none",WORK/"roi.S",work/"operands.S",*source,work/"native.o","-o",elf])
    for cmd,file in [(["nm","-n",elf],elf.with_suffix(".symbols")),(["objdump","-dw","-Mintel",elf],folder/"disassembly.txt")]:
        with file.open("xb") as fp:
            call(cmd,stdout=fp)
    assert not call(["nm","-u",elf],capture_output=True).stdout
    quant=call([elf],capture_output=True)
    expected=b"".join(p.read_bytes() for p in operands[len(labels):])
    assert len(quant.stdout)==len(expected)==output_count*4 and not quant.stderr
    (folder/"guest_output.bin").write_bytes(quant.stdout)
    vals=floats(quant.stdout)
    gpu=floats(expected)
    inputvals=[floats(p.read_bytes()) for p in operands[:len(labels)]]
    if ln:
        x,g,b=inputvals
        y,means,rstds=[],[],[]
        for i in range(n):
            row=x[512*i:512*(i+1)]
            mean=math.fsum(row)/512
            rs=1/math.sqrt(math.fsum((v-mean)**2 for v in row)/512+1e-5)
            means.append(mean); rstds.append(rs)
            y.extend((v-mean)*rs*w+bb for v,w,bb in zip(row,g,b))
        oracle=y+means+rstds
    else:
        x,w=inputvals
        oracle=[v*w[i%101] for i,v in enumerate(x)]
        assert quant.stdout==expected
    err={}
    for key,ref in [("captured_real",gpu),("independent_FP64",oracle)]:
        assert all(math.isfinite(v) and abs(v-y)<=1e-5+1e-5*abs(y) for v,y in zip(vals,ref)),(key,name,max(abs(v-y) for v,y in zip(vals,ref)))
        err[key]=max(abs(v-y) for v,y in zip(vals,ref))
    footprint=sum(len(p.read_bytes()) for p in operands)
    assert footprint<=32768
    save(dst/"arithmetic_parity.json",{"elf_sha256":sha(elf),"region_output_sha256":sha(folder/"guest_output.bin"),
        "status":"verified","source":case,"captured_values":len(vals),"max_abs":err,"nominal_input_and_output_B":footprint,
        "max_abs_tol":1e-5,"max_rel_tol":1e-5,"oracle_pins":pins(operands),"bitwise_source_match":quant.stdout==expected})
    save(folder/"real_roi_provenance.json",{"archived_operand_hashes_matched":True,"id":name,"source":case,"real_capture":sha(origin/"identity.json")})
    print("Qualified",name,n,footprint,err,flush=True)

if sys.argv[1]=="common": common()
else: guest(sys.argv[1])
