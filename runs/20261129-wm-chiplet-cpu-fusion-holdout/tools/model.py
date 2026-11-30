"""Route the existing analytical stack to one matched-work case; no timed O3 data here."""
import copy
import tempfile
from time import perf_counter_ns
from paths import *

stage,name=sys.argv[1:]
case=CASES[name]
raw=RAW/name
out=OUT/name
work=WORK/name
sys.path.insert(0,str(TRI/"tools"))
import wm_run as old

def elf(n=name):
    assert n==name
    return raw/"guests"/name
def trace(n=name):
    assert n==name
    return out/(name+"_functional.json.gz")
def oracle(n=name):
    assert n==name
    return (raw/"guest_output.bin").read_bytes().hex()
def commands(prefix):
    return [row for row in ledger() if row["event"]=="start" and row["id"].startswith(prefix)]
def starts(prefix):
    if prefix=="offline_objects_":
        return commands("zero_tick_"+name+"_")
    return commands(prefix)
def decoder_command(job,argv):
    unique="zero_tick_"+name+"_"+job.split("_")[-1]
    assert len(commands("zero_tick_"))<LOCK["budget"]["decode_only_starts_max"]
    call([sys.executable,"-B",RUN/"record.py","P4",unique,*argv],stdout=subprocess.DEVNULL)
def storage():
    size=lambda d:sum(p.stat().st_blocks*512 for p in d.rglob("*") if p.is_file() and not p.is_symlink())
    scratch=size(WORK); kept=size(RUN)-scratch
    assert kept<=LOCK["budget"]["retained_bytes"] and scratch<=LOCK["budget"]["scratch_bytes"]
    return {"kept":kept,"scratch":scratch}

plan=copy.deepcopy(old.PLAN)
limits=plan["budget"]
limits.update({"max_total_fetched_per_elf":180000,"max_binary_roi_instructions":105000,"max_serial_uops_per_elf":420000,
               "max_serial_packets_per_elf":330000,"max_branch_events":110000,
               "retained_bytes":LOCK["budget"]["retained_bytes"],"scratch_bytes":LOCK["budget"]["scratch_bytes"]})
plan["holdout"]={"programs":[name]}
# Existing ATen verification counts one BSR for each real row processed, including warm-up.
plan["scope"]["body_calls"]=LOCK["timed_calls"]*case["rows"]
plan["scope"]["setup_warm_calls"]=LOCK["warm_calls"]*case["rows"]
for k,v in {"RUN":RUN,"RAW":raw,"OUT":out,"WORK":work,"CONF":CONF,"PLAN":plan,"LIMIT":limits,
            "LOCK":CONF/"ROUND_LOCK.json","SETTINGS":CONF/"ARCH.json","ARCH":CONF/"ARCH.json",
            "NAME":name,"HOLD":[name],"DEV":[],"elf":elf,"tracepath":trace,"oracle":oracle,
            "record":decoder_command,"starts":starts,"storage":storage}.items():
    setattr(old,k,v)

def capture_stdout_to_file(module):
    # Drain verbose register diagnostics concurrently with the binary FP32 output.
    # A four-row LayerNorm result can exceed a host pipe's capacity.
    def capture(program,path):
        cmd=["/usr/bin/qemu-x86_64","-singlestep","-d","cpu,nochain","-D","/dev/stderr",elf(program)]
        print("exec",list(map(str,cmd)),flush=True)
        h=hashlib.sha256(); count=0
        with tempfile.TemporaryFile(dir=work) as data, path.open("xb") as stored:
            with subprocess.Popen(list(map(str,cmd)),stdout=data,stderr=subprocess.PIPE) as proc:
                with gzip.GzipFile(filename="",mode="wb",fileobj=stored,compresslevel=3,mtime=0) as output:
                    for line in proc.stderr:
                        h.update(line)
                        if line.startswith(b"R"): output.write(line)
                        if line.startswith(b"RIP="): count+=1
                        assert count<=limits["max_total_fetched_per_elf"]
                assert proc.wait()==0
                data.seek(0)
                assert data.read().hex()==oracle(program)
        old.write(raw/(program+"_qemu_identity.json"),{"state_count":count,"full_raw_sha256":h.hexdigest(),"register_stream_sha256":sha(path)})
    module.capture=capture
    return module

def qemu():
    import capture_region
    orig=capture_region.adapter
    def route(k,*args):
        m=orig(k,*args)
        return capture_stdout_to_file(m) if k=="functional" else m
    capture_region.adapter=route
    capture_region.qemu()

def decode():
    old.adapter("functional")
    import build_offline_input as tool
    if case["family"]=="multiply":
        assert "bsr" not in (raw/"disassembly.txt").read_text()
        tool.prove_bsr_support=lambda tr:{}
    tool.prep()

def analytic():
    from capture import groups
    from split_backend import inputs
    from time_primary import core
    parity=read(out/"serial_input_parity.json")[name]
    assert not parity["timed_counts_entering_prediction"]
    tr=read(trace()); count=len(tr["instructions"])
    assert count==parity["body_macros"]
    config=read(CONF/"ARCH.json")
    sizes=LOCK["calibration_sq"] if case["split"]=="calibration" else LOCK["test_sq"]
    gate=[(i,{"profile":f"sq{q}","role":"holdout","div":20,"code":False,"table":False}) for i,q in enumerate(sizes)]
    setup=old.adapter("supply",CON/"tools/run_supply.py")
    schedule=out/"schedule.txt"
    with schedule.open("x") as f:
        f.write(setup.schedule(name,gate,config["profiles"],parity))
    solver=call([CON/"tools/continuous_events",out/(name+".ir.gz"),schedule],capture_output=True,text=True)
    (raw/"continuous.log").write_text(solver.stdout)
    points={(r["case"],r["mode"]):r["cycles"] for r in map(json.loads,solver.stdout.splitlines())}
    assert len(points)==2*len(sizes)
    events=list(groups(out/(name+"_body_uops.tsv.gz")))[:count]
    tx=read(out/"qualified_body_transactions.json.gz")
    pipe=read(CONF/"TIMING.json")["units"]
    hit=read(TRI/"configs/CACHE_SERVICE.json"); svc=read(old.RELEASE/"configs/SERVICE_AND_RELEASE.json")
    svc["resident_read_cycles"]=hit["resident_ready_hit_cycles"]
    weights=read(old.BASE/"derived/calibration.json")["coefficients"]
    result={}
    for i,q in enumerate(sizes):
        t0=perf_counter_ns()
        arch=config["profiles"][f"sq{q}"]
        args=inputs(tr,events,tx,arch,config,pipe,hit)
        b=core(*args,arch,svc,weights,count)
        r,h=points[i,0],points[i,1]
        result[q]={"cycles":b+r-h,"B":b,"R":r,"H":h,"backend_wall_ns":perf_counter_ns()-t0,
                   "model_load_service_counts":dict(args[3]),"region_macros":count,"store_uops":sum(z[4] for g in tx for z in g)}
    save(out/"analytical.json",{"case":name,"source":"Concorde project baseline B+R-H, unchanged",
        "points":result,"input_pins":pins([trace(),out/(name+".ir.gz"),elf(),schedule,out/"arithmetic_parity.json",
          out/(name+"_body_uops.tsv.gz"),out/"qualified_body_transactions.json.gz",old.BASE/"derived/calibration.json",
          old.RELEASE/"configs/SERVICE_AND_RELEASE.json",CONF/"ARCH.json",CONF/"TIMING.json"])})
    print(name,result,flush=True)
if stage=="qemu": qemu()
elif stage=="decode": decode()
elif stage=="encode":
    import encode_region
    encode_region.main()
elif stage=="analytic": analytic()
else: raise ValueError(stage)
