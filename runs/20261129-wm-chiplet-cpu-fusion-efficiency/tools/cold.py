"""Reproduce trace preparation and tool build costs on the two budgeted CPU lanes."""
import gzip
import shutil
from concurrent.futures import ThreadPoolExecutor
from ctx import *
C=TMP/"cold"
NAMES=("cal_ln","cal_mul")
def link(source,dest):
    assert source.is_file()
    dest.symlink_to(source)
def compile_tools():
    for folder in ("tools","configs","raw/P4","raw/P2","runtime/work","derived"):
        (C/folder).mkdir(parents=True,exist_ok=True)
    link(R/"record.py",C/"record.py");link(R/"commands.log",C/"commands.log")
    for f in ("ROUND_LOCK.json","ARCH.json","TIMING.json","OFFLINE_DECODE_LOCK.json"):link(OLD/"configs"/f,C/"configs"/f)
    link(OLD/"tools/offline_gem5_objects.py",C/"tools/offline_gem5_objects.py")
    link(OLD/"tools/layernorm_rows.cpp",C/"tools/layernorm_rows.cpp")
    (C/"raw/P2/106").symlink_to(OLD/"raw/P2/106",target_is_directory=True)
    for f in ("native.c","roi.S","mul.c"):link(OLD/"runtime/work"/f,C/"runtime/work"/f)
    link(TMP/"aten.o",C/"runtime/work/aten.o")
    for f,source,log,tool in (("continuous_events",CON,"compile_timed_engine","continuous_events.cpp"),
                              ("offline_decode.so",TRI,"compile_offline_decoder_v2","offline_decode.cc")):
        event=next(e for e in map(json.loads,(source/"commands.log").read_text().splitlines()) if e["id"]==log and e["event"]=="start")
        argv=event["argv"][:]
        argv[argv.index("-o")+1]=str(C/"tools"/f)
        if "-MF" in argv:argv[argv.index("-MF")+1]=str(C/"tools/offline_decode.d")
        j=next(i for i,p in enumerate(argv) if p.endswith("/"+tool));argv[j]=str(source/"tools"/tool)
        cmd(argv,cwd=C)
def live_qemu(name):
    # Recapture with original binary to measure the acquisition itself and check control flow.
    # Replay the frozen register snapshot for encoding: the host environment can relocate the virtual stack.
    src=OLD/"raw/P4"/name
    def rip_hash(stream):
        h=hashlib.sha256();n=0
        for line in stream:
            if line.startswith(b"RIP="):h.update(line.split(b" ",1)[0]);n+=1
        return h.hexdigest(),n
    args=["/usr/bin/qemu-x86_64","-singlestep","-d","cpu,nochain","-D","/dev/stderr",src/"guests"/name]
    out=C/"runtime/work"/name/"reacquired_output.bin"
    print("exec",shlex.join(list(map(str,args))),flush=True)
    with out.open("xb") as buf,subprocess.Popen(list(map(str,args)),stdout=buf,stderr=subprocess.PIPE) as p:
        actual=rip_hash(p.stderr);assert p.wait()==0
    with gzip.open(src/(name+"_registers.gz"),"rb") as f:expect=rip_hash(f)
    assert expect==actual and sha(out)==sha(src/"guest_output.bin")
    return {"dynamic_pc_and_length":actual,"output_sha256":sha(out)}
def single(args):
    try:
        lane,name=args
        # The worker is a subprocess pinned before any CPU-heavy work.
        if sys.argv[-1]!="worker":
            cmd(["taskset","-c",LOCK["budget"]["host_cpus"][lane],sys.executable,"-B",__file__,name,"worker"]);return
        cmd([sys.executable,"-B",R/"tools/cold_stage.py",name,"guest"])
        rd=C/"raw/P4"/name;old=OLD/"raw/P4"/name
        assert sha(rd/"guests"/name)==sha(old/"guests"/name) and sha(rd/"guest_output.bin")==sha(old/"guest_output.bin")
        for fname in (f"{name}_registers.gz",f"{name}_qemu_identity.json"):link(old/fname,rd/fname)
        for fname in ("analytical.json","schedule.txt"):link(OLD/"derived"/name/fname,C/"derived"/name/fname)
        evidence=live_qemu(name)
        for stage in ("qemu","decode","encode"):
            cmd([sys.executable,"-B",R/"tools/cold_stage.py",name,stage])
        dd=C/"derived"/name
        for f in (name+"_functional.json.gz",name+"_body_uops.tsv.gz","qualified_body_transactions.json.gz",name+".ir.gz"):
            old=OLD/"derived"/name/f; new=dd/f
            assert gzip.decompress(new.read_bytes())==gzip.decompress(old.read_bytes()),f
        # Includes byte-qualified ordered operand accesses and dependency edges from exactly the published stream.
        save(dd/"cold_parity.json",{**evidence,"functional_trace_uops_transactions_ir":"decompressed byte equality",
            "fresh_source_files":pins([dd/f for f in (name+"_functional.json.gz",name+"_body_uops.tsv.gz","qualified_body_transactions.json.gz",name+".ir.gz")])})
    except Exception:
        import traceback
        traceback.print_exc()
        raise
if __name__=="__main__":
    if sys.argv[-1]=="worker":single((NAMES.index(sys.argv[1]),sys.argv[1]))
    else:
        compile_tools()
        with ThreadPoolExecutor(2) as pool:list(pool.map(single,enumerate(NAMES)))
        save(OUT/"COLD_REBUILD.json",{name:read(C/"derived"/name/"cold_parity.json") for name in NAMES})
