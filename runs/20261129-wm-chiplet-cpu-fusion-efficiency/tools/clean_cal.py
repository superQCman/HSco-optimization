"""Isolated wall timing repeat of both sealed development jobs, and reference determinism check."""
from concurrent.futures import ThreadPoolExecutor
from ctx import *
qs=LOCK["cal_sq"];file=RAW/"launches.jsonl"
before=list(map(json.loads,file.read_text().splitlines()))
assert sum(z["role"] in ("cal","clean_cal") for z in before)+len(qs)<=LOCK["budget"]["calibration_o3_starts_max"]
def lane(i):
    q=qs[i];suite=RAW/"suite106";d=RAW/f"clean_cal_sq{q}";d.mkdir()
    args=["taskset","-c",LOCK["budget"]["host_cpus"][i],GEM,"-d",d,R/"tools/whole_o3.py",CONF/"ARCH.json",q,suite/"walker",P2/"106/cases.json","/walker/cpu/walker"]
    with file.open("a") as f:f.write(json.dumps({"role":"clean_cal","q":q,"argv":list(map(str,args)),"start_ns":time.monotonic_ns()})+"\n")
    with (d/"gem5.log").open("xb") as f:cmd(args,stdout=f,stderr=subprocess.STDOUT)
    assert sha(d/"output.bin")==read(suite/"parity.json")["cpu_output"]
    (d/"output.bin").unlink()
    frozen=read(RAW/f"cal_sq{q}/reference.json")["rows"];measured=read(d/"reference.json")["rows"]
    assert [[v[k] for k in ("id","begin","end","cycles")] for v in measured]==[[v[k] for k in ("id","begin","end","cycles")] for v in frozen]
    return {v["id"]:v["cycles"] for v in measured}
if __name__=="__main__":
    t=time.perf_counter()
    with ThreadPoolExecutor(2) as ex:values=list(ex.map(lane,range(len(qs))))
    save(OUT/"CLEAN_CAL.json",{"wall_s":time.perf_counter()-t,"reference_cycle_match":dict(zip(qs,values))})
