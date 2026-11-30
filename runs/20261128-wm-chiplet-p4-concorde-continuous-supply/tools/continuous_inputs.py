"""Local case routing and identities; inherited runs are read-only."""
import sys,os,gzip,json,hashlib,importlib.util
from pathlib import Path
from datetime import datetime,timezone
RUN=Path(__file__).resolve().parents[1]
S=RUN.parent/"20261128-wm-chiplet-p4-concorde-frontend-transfer"
T=RUN.parent/"20261128-wm-chiplet-p4-concorde-window-interventions"
sys.path.insert(0,str(S/"tools"))
import context as previous
from context import ROOT,BASE,RELEASE,GRID,BLIND,HUFF,DECODED,LQ,PAPER,GEM5,ATOMIC,PROBE,REPLAY,ARCH,read,write,digest,command,identity,config_dict,text_section
RAW,OUT,WORK,CONF=RUN/"raw/P4",RUN/"derived",RUN/"runtime/work",RUN/"configs"
LOCK=CONF/"BUDGET_LOCK.json";SETTINGS=CONF/"ARCHITECTURES.json";PLAN=read(LOCK);LIMIT=PLAN["budget"]
DEV,HOLD=PLAN["development"]["programs"],PLAN["holdout"]["programs"]
def elf(n):return RAW/"guests"/n if n in HOLD else previous.elf(n)
def tracepath(n):return OUT/(n+"_functional.json.gz") if n in HOLD else previous.tracepath(n)
def oracle(n):return read(OUT/"guests.json")[n]["checksum"] if n in HOLD else previous.oracle(n)
def profiles(role):return [f"{c}_q{q}" for c in PLAN[role]["caches"] for q in PLAN[role]["queues"]]
def events():return [json.loads(l) for l in (RUN/"commands.log").read_text().splitlines()]
def record(job,argv):
    from subprocess import DEVNULL
    return command([sys.executable,"-B",RUN/"record.py","P4",job,*argv],stdout=DEVNULL)
def storage():
    def alloc(p):return sum(f.stat().st_blocks*512 for f in [p,*p.rglob("*")] if not f.is_symlink())
    scratch=alloc(WORK);keep=alloc(RUN)-scratch
    assert scratch<=LIMIT["scratch_bytes"] and keep<=LIMIT["retained_bytes"],(scratch,keep)
    return [keep,scratch]
def adapter(name):
    spec=importlib.util.spec_from_file_location("continuous_"+name,BASE/"tools"/(name+".py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    for key in ("RUN","RAW","OUT","WORK","CONF","PLAN","LIMIT","LOCK","SETTINGS","elf","tracepath","oracle","record","events","profiles","storage"):setattr(m,key,globals()[key])
    return m
def condition(n,prof,code=False,table=False,div=20):
    key=f"{n}/{prof}"+(f"/code{int(code)}_table{int(table)}_div{div}" if code or table or div!=20 else "")
    return {"key":key,"program":n,"profile":prof,"code":code,"table":table,"div":div,"role":"holdout" if n in HOLD else "development"}
def cases():
    natural=read(S/"derived/predictions.json")
    tests=[condition(n,p) for n in HOLD for p in profiles("holdout")]
    dev=[condition(n,p) for k,v in natural.items() if v["state"]=="natural" for n,p in [k.split("/")]]
    dev.extend(condition(v["program"],v["profile"],v["code"],v["table"],v["div"]) for v in read(T/"configs/CELLS.json")["cells"] if v["code"] or v["table"] or v["div"]!=20)
    dev.extend(condition(n,"larger_q11",True) for n in ("wiki_insertion","nettle_sha256_compress"))
    result=dev+tests
    assert len({c["key"] for c in result})==len(result)<=LIMIT["max_points"]
    return result
def freeze():
    src=read(ARCH);archs=dict(read(S/"configs/ARCHITECTURES.json")["profiles"])
    for n in DEV:
        owner=previous.parent(n)
        old=read(owner/"configs/ARCHITECTURES.json")["profiles"]
        for k,v in old.items():
            if k in archs:assert archs[k]==v
            archs[k]=v
    for p in profiles("holdout"):
        cache,q=p.split("_q");archs[p]={**src["profiles"][cache+"_q4"],"load_queue":int(q)}
    write(SETTINGS,{**src,"profiles":archs});write(CONF/"CASES.json",cases())
    (CONF/"CACHE_SERVICE.json").write_bytes((BASE/"configs/CACHE_SERVICE.json").read_bytes())
    pipe=read(DECODED/"configs/PUBLIC_PIPELINE.json");pub=ROOT/pipe["source"]
    cfg=config_dict(gzip.decompress(pub.read_bytes()).decode())
    core={k:int(v) for k,v in cfg["system.cpu"].items() if k.endswith(("Width","Delay")) or k in ("fetchBufferSize","fetchQueueSize","numIQEntries","cacheLoadPorts","cacheStorePorts","squashWidth")}
    names={"l1i":"system.cpu.icache","l1d":"system.cpu.dcache","l2":"system.l2","llc":"system.l3"}
    cache={key:{k:int(cfg[name][k]) for k in ("mshrs","tgts_per_mshr","tag_latency","data_latency","response_latency","assoc","size")} for key,name in names.items()}
    mem=cfg["system.memory"];period=int(cfg[cfg["system.cpu"]["clk_domain"]]["clock"]);assert period==500
    write(CONF/"TIMING.json",{"stages":core,"cache":cache,"public_source":pipe["source"],"ticks_per_cycle":period,
           "bandwidth_ticks_per_byte":float(mem["bandwidth"]),"line_bytes":src["cache_line_bytes"],"load_store_order":cfg["system.cpu"]["needsTSO"],
           "service":read(RELEASE/"configs/SERVICE_AND_RELEASE.json")["write_service_cycles"],"units":pipe,
           "fetch":read(S/"configs/FETCH_PIPELINE.json")})
    pins=[LOCK,SETTINGS,CONF/"CASES.json",CONF/"TIMING.json",GEM5,ATOMIC,PROBE,REPLAY,ARCH,pub,DECODED/"tools/atomic_decode.so",
        S/"tools/branch_probe.so",S/"tools/front_model.py",T/"configs/CELLS.json",BASE/"derived/calibration.json",next((HUFF/"sources").glob("embench-*.tar.gz")),
        *[elf(n) for n in DEV],*[tracepath(n) for n in DEV],*[S/"raw/P4"/("decode_"+n)/"uops.tsv.gz" for n in DEV]]
    write(RUN/"environment/source_hashes.json",{str(p.relative_to(ROOT)):digest(p) for p in pins})
    import subprocess
    git={}
    for name,args in (("commit",["rev-parse","--verify","HEAD"]),("dirty_patch",["diff","--binary","HEAD"])):
        ret=subprocess.run(["git","-C",str(ROOT),*args],capture_output=True)
        git[name]={"exit_code":ret.returncode,"reason":ret.stderr.decode().splitlines()[:2]}
        if not ret.returncode:(RUN/"environment"/(name+".txt")).write_bytes(ret.stdout)
    write(RUN/"environment/host.json",{"utc":datetime.now(timezone.utc).isoformat(),"affinity":sorted(os.sched_getaffinity(0)),
          "hostname":os.uname().nodename,"kernel":os.uname().release,"python":sys.version,"git":git})
    write(RUN/"manifest.start.json",{"frozen_budget":digest(LOCK),"sources":digest(RUN/"environment/source_hashes.json"),"storage":storage()})
    print("Frozen",len(cases()),"conditions, 16 independent labels.",storage())
if __name__=="__main__":freeze()

