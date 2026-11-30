from ctx import *
import platform
previous=RUNS/"20261129-wm-chiplet-cpu-fusion-queue-boundary"
assert not list(P2.glob("[0-9]*")) and not list(RAW.glob("*sq*"))
all_dev=set(LOCK["cal_sq"]+LOCK["row_probes"]+LOCK["full_probes"])
assert not set(LOCK["blind_sq"]) & all_dev
arch=read(previous/"configs/ARCH.json")
base=arch["profiles"]["sq32"]
arch["profiles"]={f"sq{q}":{**base,"store_queue":q} for q in sorted(all_dev|set(LOCK["sq"]))}
save(CONF/"ARCH.json",arch)
source=read(previous/"configs/seed139.json")
for seed,k,split in ((149,1,"development"),(151,8,"heldout")):
    sc=dict(source["scenario"],seed=seed,steps=k,scene_id=f"walker-walk-{seed}",split=split,timing_window=LOCK["selection"])
    save(CONF/f"seed{seed}.json",{"scenario":sc,"effective":{**source["effective"],"scenario":sc}})
for tag,args in (("head",["rev-parse","--verify","HEAD"]),("patch",["diff","--binary","HEAD"])):
    cp=subprocess.run(["git","-C",str(ROOT),*args],capture_output=True)
    (R/"environment"/(tag+".log")).write_bytes(cp.stdout if not cp.returncode else cp.stderr)
save(R/"environment/host.json",{"host":platform.node(),"kernel":platform.release(),"python":sys.version,"affinity":sorted(os.sched_getaffinity(0)),"lanes":LOCK["budget"]["host_cpus"],"gem5":str(GEM)})
fs=[previous/"manifest.json",R/"record.py",GEM,ROOT/"wm_h100_phase0"/sc["checkpoint"],P3/"model_snapshot/capture_td.py",P3/"model_snapshot/capture_common_fp32.py",*CONF.glob("*.json"),R/"tools/capture.py",R/"tools/capture_seed.sh",R/"tools/start.py",R/"tools/build_guest.py",R/"tools/suite.c"]
save(R/"manifest.start.json",{"utc":datetime.now(timezone.utc).isoformat(),"pins":pins(fs),"target_timing_opened":False,"git":"see environment/head.log and patch.log","goals":LOCK["acceptance"]})
