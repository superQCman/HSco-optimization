from continuous_inputs import *
import tempfile,subprocess
def run(n):
    dest=RAW/("full_"+n)
    if (dest/"files.json").exists():return
    starts=[e for e in events() if e["event"]=="start" and e["argv"][0]==str(ATOMIC)]
    assert len(starts)<LIMIT["max_atomic_processes"] and len(list(RAW.glob("full_*/files.json")))<LIMIT["max_complete_atomic_inputs"]
    job="atomic_"+n+"_"+str(1+sum(n in e["id"] for e in starts))
    with tempfile.TemporaryDirectory(prefix=n+"_",dir=WORK) as tmp:
        folder=Path(tmp)
        args=[ATOMIC,"-d",folder,RUN/"tools/atomic_full.py",SETTINGS,profiles("holdout")[0],elf(n),oracle(n),
              DECODED/"tools/atomic_decode.so",S/"tools/branch_probe.so",RUN/"tools/access_probe.so"]
        try:record(job,args);err=None
        except subprocess.CalledProcessError as e:err=e
        out=(RAW/("failed_"+job)) if err else dest
        out.mkdir();members={}
        for name in ("uops.tsv.gz","branch.tsv.gz","access.tsv.gz","config.ini","stats.txt","guest_result.bin"):
            p=folder/name
            if not p.is_file():continue
            data=p.read_bytes();packed=name in ("config.ini","stats.txt")
            dst=out/(name+".gz" if packed else name);dst.write_bytes(gzip.compress(data,compresslevel=4,mtime=0) if packed else data)
            assert (gzip.decompress(dst.read_bytes()) if packed else dst.read_bytes())==data
            members[name]={"archive_sha256":digest(dst),"sha256":hashlib.sha256(data).hexdigest(),"bytes":len(data)}
        write(out/"files.json",{"members":members,"job":job,"elf":digest(elf(n)),"exit_code":err.returncode if err else 0})
        if err:raise err
        print(n,storage(),flush=True)
if __name__=="__main__":
    for name in (DEV+HOLD if sys.argv[1]=="all" else [sys.argv[1]]):run(name)

