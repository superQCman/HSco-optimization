from datetime import datetime, timezone
import platform
from paths import *

assert not any((RUN/"raw/P2").iterdir()) and not list(RAW.glob("gem5*"))
env = RUN/"environment"
for what, args in (("head",["rev-parse","--verify","HEAD"]),("dirty",["diff","--binary","HEAD"])):
    cp = subprocess.run(["git","-C",str(ROOT),*args],capture_output=True)
    (env/(what+".log")).write_bytes(cp.stdout if cp.returncode == 0 else cp.stderr)
    save(env/(what+".json"), {"status":"verified" if cp.returncode==0 else "blocked","exit":cp.returncode})
save(env/"host.json",{"host":platform.node(),"kernel":platform.release(),"cpus_available":sorted(os.sched_getaffinity(0)),
    "cpu":next(x.split(":",1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name")),
    "python":sys.version,"compiler":subprocess.check_output(["gcc","-dumpfullversion"],text=True).strip()})
base = read(TRI/"configs/ARCHITECTURES.json")
base["profiles"] = {f"sq{q}":{**base["profiles"]["xeon_proxy"],"store_queue":q} for q in LOCK["test_sq"]}
save(CONF/"ARCH.json", base)
pinned = [CONF/"ROUND_LOCK.json",CONF/"ARCH.json",RUN/"record.py",GEM,TRI/"sources/aten_fp32_row.cpp",
          TRI/"sources/pytorch_2_7_1_headers.tar.gz",TRI/"tools/encode_region.py",TRI/"tools/split_backend.py",
          CON/"tools/time_primary.py",CON/"tools/continuous_events",JOINT/"tools/run_o3_sq.py",JOINT/"runtime/work/sq_probe.so",
          SHARED/"tools/cpu_guest.c",TRI/"sources/roi_x86.S",TRI/"sources/native_clock.c",SHARED/"tools/offline_decode.so",
          SHARED/"tools/offline_gem5_objects.py", P3/"model_snapshot/capture_td.py",P3/"model_snapshot/capture_common_fp32.py"]
for seed, origin, saved in [(106,P3,"td_capture"),(119,SHARED,"walker_119")]:
    logical = origin/"workloads/tdmpc2_adarep/logical_ir.json"
    trace = origin/f"raw/P2/{saved}/trace.json"
    cfg = origin/"configs/TD_SCENARIO.json"
    needed = [v for v in CASES.values() if v["seed"]==seed]
    events = {e["event_id"]:e for e in read(logical)["nodes"] if e["event_id"] in {s["event"] for s in needed}}
    assert len(events)==len(needed)
    capture = read(trace)
    data={"scenario":read(cfg),"effective":read(origin/"configs/effective_A.json")["effective"],
          "baseline":{k:v for k,v in capture.items() if k in ["steps","initial_state"]},"nodes":events}
    data["baseline"]["steps"]=data["baseline"]["steps"][:2]
    assert data["scenario"]["seed"]==seed
    save(CONF/f"seed{seed}.json",data)
    pinned.extend([logical,trace,cfg,origin/"configs/effective_A.json",CONF/f"seed{seed}.json",ROOT/"wm_h100_phase0"/data["scenario"]["checkpoint"]])
pinned.extend(p for p in (RUN/"tools").glob("*") if p.is_file())
save(RUN/"manifest.start.json",{"frozen":datetime.now(timezone.utc).isoformat(),"input_pins":pins(pinned),"git":read(env/"head.json")["status"],"heldout_labels":0})
print("Locked 4 calibration cells, 12 blind validation cells; target predictions must precede held-out O3.")
