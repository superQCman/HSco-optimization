"""Paired wall clock and independent gem5 references. One process per candidate."""
from concurrent.futures import ThreadPoolExecutor
import configparser
from ctx import *

def run(role):
    assert role in ("cal","direct")
    direct=role=="direct"; seed=LOCK["holdout_seed"] if direct else LOCK["development_seed"]
    qs=LOCK["sq"] if direct else LOCK["cal_sq"]+LOCK["ln_cal_extra"]
    if direct:
        seal=read(OUT/"FORECAST_SEAL.json");verify(seal["pins"])
        assert seal["holdout_seed"]==seed and len(seal["predictions"])==44
    jobs=RAW/"launches.jsonl"
    others=list(map(json.loads,jobs.read_text().splitlines())) if jobs.exists() else []
    assert not any(j["role"]==role for j in others)
    assert len(qs)<=LOCK["budget"]["primary_direct_starts_max" if direct else "calibration_o3_starts_max"]
    suite=RAW/f"suite{seed}";guest=suite/"walker";base=read(suite/"parity.json")
    assert base["elf"]==sha(guest)
    def one(q,lane):
        path=RAW/f"{role}_sq{q}";path.mkdir()
        scope="ln_prefix" if not direct and q in LOCK["ln_cal_extra"] else "whole"
        argv=list(map(str,["taskset","-c",LOCK["budget"]["host_cpus"][lane],GEM,"-d",path,R/"tools/whole_o3.py",CONF/"ARCH.json",q,guest,P2/str(seed)/"cases.json","/walker/cpu/walker",scope]))
        t=time.perf_counter()
        with jobs.open("a") as f:f.write(json.dumps({"role":role,"q":q,"scope":scope,"argv":argv,"start_ns":time.monotonic_ns()})+"\n")
        with (path/"gem5.log").open("xb") as log:cmd(argv,stdout=log,stderr=subprocess.STDOUT)
        span=time.perf_counter()-t
        rec=read(path/"reference.json"); segments=base["segment_hashes"][:2] if scope=="ln_prefix" else base["segment_hashes"]
        assert [v["id"] for v in rec["rows"]]==[v["id"] for v in segments] and rec["scope"]==scope and rec["sq"]==q and rec["period_ps"]==500
        ini=configparser.ConfigParser(strict=False);ini.read(path/"config.ini")
        assert ini["system.cpu"]["sqentries"]==str(q) and ini["system.clk_domain"]["clock"]=="500"
        with (path/"output.bin").open("rb") as f:
            for z in segments: assert hashlib.sha256(f.read(z["bytes"])).hexdigest()==z["output_sha256"]
            assert not f.read(1)
        digest=sha(path/"output.bin")
        save(path/"verified.json",{"sq":q,"scope":scope,"gem5_process_s":span,"output":digest,"config_sha":sha(path/"config.ini"),"labels":sha(path/"reference.json"),"verified_segments":len(segments)})
        (path/"output.bin").unlink()
    start=time.perf_counter()
    def worker(i):
        for q in qs[i::2]:one(q,i)
    with ThreadPoolExecutor(2) as pool:list(pool.map(worker,range(2)))
    save(OUT/f"{role}_wall.json",{"span_s":time.perf_counter()-start,"host_cpus":LOCK["budget"]["host_cpus"],"q":qs,"parallel_jobs":2})
if __name__=="__main__":run(sys.argv[1])

