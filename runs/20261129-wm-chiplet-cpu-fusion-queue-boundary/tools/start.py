from ctx import *
import platform
import shutil
prev=RUNS/"20261129-wm-chiplet-cpu-fusion-efficiency"
assert not (RAW/"launches.jsonl").exists() and not (P2/str(LOCK["holdout_seed"])).exists()
for x in ("ln_cal_extra","blind_sq"):
    assert not set(LOCK[x]) & set(LOCK["cal_sq"])
assert not set(LOCK["ln_cal_extra"]) & set(LOCK["blind_sq"])
arch=read(prev/"configs/ARCH.json")
a=arch["profiles"]["sq32"]
arch["profiles"]={f"sq{q}":{**a,"store_queue":q} for q in LOCK["structural_sq"]}
save(CONF/"ARCH.json",arch)
source=read(prev/"configs/seed137.json")
sc=dict(source["scenario"],seed=139,scene_id="walker-walk-139",split="heldout",timing_window="Four continuous Walker environment steps. Timed CPU reference consists of selected source operators' explicit x86 ROI projections.")
save(CONF/"seed139.json",{"scenario":sc,"effective":{**source["effective"],"scenario":sc}})
shutil.copy2(prev/"configs/seed106.json",CONF/"seed106.json")
for tag,args in (("head",["rev-parse","--verify","HEAD"]),("patch",["diff","--binary","HEAD"])):
    cp=subprocess.run(["git","-C",str(ROOT),*args],capture_output=True)
    (R/"environment"/(tag+".log")).write_bytes(cp.stdout if not cp.returncode else cp.stderr)
    print(tag,cp.returncode)
save(R/"environment/host.json",{"host":platform.node(),"kernel":platform.release(),"python":sys.version,"cpus":LOCK["budget"]["host_cpus"],"affinity":sorted(os.sched_getaffinity(0)),"gem5":str(GEM),"gpu":"offline local image; device availability checked at acquisition"})
src=[prev/"manifest.json",prev/"raw/P2/106/identity.json",prev/"raw/P2/106/cases.json",prev/"cost_ledger.csv",prev/"derived/SHORT_LN_DIAGNOSIS.json",prev/"derived/FULL_LN_DIAGNOSIS.json",OLD/"configs/TIMING.json",R/"record.py",GEM,ROOT/"wm_h100_phase0"/sc["checkpoint"],P3/"model_snapshot/capture_td.py",P3/"model_snapshot/capture_common_fp32.py",*CONF.glob("*.json"),R/"tools/capture.py",R/"tools/capture_seed.sh",R/"tools/start.py"]
save(R/"manifest.start.json",{"utc":datetime.now(timezone.utc).isoformat(),"pins":pins(src),"target_timing_opened":False,"git":"see exact git diagnostics in environment; no repository metadata initialized","goals":LOCK["acceptance"]})
print("Frozen before workload acquisition or new simulation.")

