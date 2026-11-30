from concurrent.futures import ThreadPoolExecutor
import configparser
from ctx import *

role=sys.argv[1]
seed=106 if role=="cal" else 137
sizes=LOCK["cal_sq"] if role=="cal" else LOCK["sq"]
if role=="direct":
    seal=read(OUT/"FORECAST_SEAL.json");verify(seal["pins"])
assert role in ("direct","cal")
cap=LOCK["budget"]["calibration_o3_starts_max" if role=="cal" else "primary_direct_starts_max"]
start=time.perf_counter()
starts=RAW/"launches.jsonl"
def one(q,lane):
    base=RAW/f"suite{seed}";expect=read(base/"parity.json");guest=base/"walker"
    assert sha(guest)==expect["elf"]
    d=RAW/f"{role}_sq{q}";d.mkdir()
    path="/walker/cpu/walker"   # Stable SE argv across candidates and input regions; executable is resolved separately.
    args=["taskset","-c",str(LOCK["budget"]["host_cpus"][lane]),GEM,"-d",d,R/"tools/whole_o3.py",CONF/"ARCH.json",q,guest,P2/str(seed)/"cases.json",path]
    argv=list(map(str,args));t=time.perf_counter()
    with starts.open("a") as f:f.write(json.dumps({"role":role,"q":q,"argv":argv,"start_ns":time.monotonic_ns()})+"\n")
    with (d/"gem5.log").open("xb") as f:cmd(argv,stdout=f,stderr=subprocess.STDOUT)
    wall=time.perf_counter()-t
    assert sha(d/"output.bin")==expect["cpu_output"]
    ini=configparser.ConfigParser(strict=False);ini.read(d/"config.ini")
    assert int(ini["system.cpu"]["sqentries"])==q and int(ini["system.clk_domain"]["clock"])==500
    rec=read(d/"reference.json");assert len(rec["rows"])==len(expect["segment_hashes"])
    save(d/"verified.json",{"sq":q,"gem5_process_s":wall,"output":expect["cpu_output"],"config_sha":sha(d/"config.ini"),"labels":sha(d/"reference.json")})
    # Generated duplicate output is scratch; CPU oracle, every segment hash and all raw event intervals are retained.
    (d/"output.bin").unlink()
    return wall
def lane(i):
    for q in sizes[i::2]:one(q,i)
prior=[json.loads(l) for l in starts.read_text().splitlines()] if starts.exists() else []
assert sum(v["role"]==role for v in prior)+len(sizes)<=cap
with ThreadPoolExecutor(max_workers=2) as ex:list(ex.map(lane,[0,1]))
save(OUT/f"{role}_wall.json",{"span_s":time.perf_counter()-start,"host_cpus":LOCK["budget"]["host_cpus"],"q":sizes,"parallel_jobs":2})
print(role,"completed",sizes)
