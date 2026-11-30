import array
import math
import tarfile
from ctx import *

def shared():
    inc=TMP/"include"
    inc.mkdir()
    with tarfile.open(TRI/"sources/pytorch_2_7_1_headers.tar.gz","r:gz") as t:
        data=t.getmembers()
        assert sum(m.size for m in data)<36*1024**2 and all(not Path(m.name).is_absolute() and ".." not in Path(m.name).parts and (m.isdir() or m.isfile()) for m in data)
        t.extractall(inc)
    flags=["-std=gnu++17","-O3","-march=x86-64","-mtune=generic","-mno-avx","-ffp-contract=off",
        "-fno-math-errno","-fno-tree-loop-distribute-patterns","-ffunction-sections","-fdata-sections","-fno-stack-protector",
        "-fno-pie","-mstringop-strategy=byte_loop","-DNDEBUG","-Wno-psabi","-fno-threadsafe-statics","-fno-exceptions","-fno-rtti",
        "-DCPU_CAPABILITY=DEFAULT","-DCPU_CAPABILITY_DEFAULT"]
    cmd(["g++",*flags,"-I"+str(inc),"-c",TRI/"sources/aten_fp32_row.cpp","-o",TMP/"aten.o"])
    init=cmd(["objdump","-dr","--section=.text.startup._GLOBAL__sub_I_layernorm_row",TMP/"aten.o"],capture_output=True,text=True).stdout
    assert "__cxa_atexit" in init and "_ZNSt8ios_base4InitC1Ev" in init
    cmd(["objcopy","--remove-section=.init_array",TMP/"aten.o"])
    retained=(TRI/"sources/roi_x86.S").read_text().split(".type run_roi,@function")[1]
    header=".text\n.global _start, run_roi, roi_begin, roi_end, emit_bytes\n_start:\n mov (%rsp),%edi\n and $-16,%rsp\n call execute_window\n mov %eax,%edi\n mov $60,%eax\n syscall\n.type run_roi,@function"
    (TMP/"roi.S").write_text(header+retained)
    cmd(["gcc","-O2","-march=x86-64","-fno-tree-vectorize","-fno-stack-protector","-fno-pie","-c",R/"tools/suite.c","-o",TMP/"suite.o"])

def build(seed):
    d=P2/str(seed);cases=read(d/"cases.json"); suite=RAW/f"suite{seed}";suite.mkdir();prog=suite/"walker"
    dat=[".section .rodata"]; table=[".balign 64",".global workload","workload:"]
    for c in cases:
        labels=[]; dat.append(".balign 4096")
        ln=c["family"].startswith("ln")
        for j,x in enumerate(c["files"]):
            p=d/x["name"];assert p.stat().st_size==x["size"] and sha(p)==x["sha256"]
            if j>=(3 if ln else 2):continue
            if j==0 and c.get("backing_x"):
                real=p.read_bytes(); ref=c["backing_x"]; p=d/ref["name"]
                assert sha(p)==ref["sha256"] and p.stat().st_size==24*512*4 and p.read_bytes().startswith(real)
            label=f"v_{c['id']}_{j}";labels.append(label)
            dat.extend([".balign 64",".global "+label,label+":",f'.incbin "{p}"'])
        if not ln:labels.append("0")
        table+=[".quad "+",".join(labels),f".long {c['rows']},{int(ln)}"]
    table+=[".zero 32",'.section .note.GNU-stack,"",@progbits']
    asm=suite/"data.S";asm.write_text("\n".join(dat+table)+"\n")
    cmd(["gcc","-static","-nostdlib","-no-pie","-Wl,--gc-sections","-Wl,--build-id=none",TMP/"roi.S",TMP/"suite.o",TMP/"aten.o",asm,"-o",prog])
    assert not cmd(["nm","-u",prog],capture_output=True).stdout
    for name,tool in [("symbols",["nm","-n"]),("disasm",["objdump","-dw","-Mintel"])]:
        with (suite/name).open("xb") as f:cmd([*tool,prog],stdout=f)
    with (suite/"cpu_output.bin").open("xb") as f:cmd([prog],stdout=f)
    digest=[]; maxerr=0
    with (suite/"cpu_output.bin").open("rb") as src:
        for c in cases:
            ln=c["family"].startswith("ln"); n=c["rows"]; b=src.read(n*(514 if ln else 101)*4)
            gpu=b"".join((d/z["name"]).read_bytes() for z in c["files"][(3 if ln else 2):])
            assert len(b)==len(gpu)
            if ln:
                ours=array.array("f");ours.frombytes(b);ref=array.array("f");ref.frombytes(gpu)
                emax=0.
                for x,y in zip(ours,ref):
                    e=abs(x-y)
                    if not e<=1e-5+1e-5*abs(y):raise ValueError((c["id"],x,y))
                    emax=max(emax,e)
                maxerr=max(maxerr,emax)
            else:assert b==gpu
            digest.append({"id":c["id"],"output_sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b)})
        assert not src.read(1)
    save(suite/"parity.json",{"real_captured_rows":sum(c["rows"] for c in cases),"cpu_output":sha(suite/"cpu_output.bin"),
        "elf":sha(prog),"segment_hashes":digest,"max_ln_abs_error":maxerr,"mul_bitwise":True})
    print("Functional verification",seed,len(cases),maxerr)
if sys.argv[1]=="common":shared()
else:build(int(sys.argv[1]))
