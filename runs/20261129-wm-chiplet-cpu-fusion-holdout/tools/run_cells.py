"""Run the frozen list on at most two reserved host CPUs, retaining every attempted command."""
from concurrent.futures import ThreadPoolExecutor
from paths import *

stage=sys.argv[1]
budget=LOCK["budget"]
caps={"guest":budget["guest_links_max"],"qemu":budget["qemu_trace_starts_max"],"decode":budget["decode_only_starts_max"],
      "encode":9,"analytic":budget["analytic_case_capacity_evaluations_max"],"cal":budget["calibration_O3_starts_max"],
      "test":budget["heldout_O3_starts_max"],"native":budget["native_timing_jobs_max"]}
assert stage in caps
if stage in ["test","native"]:
    assert (OUT/"PREDICTION_SEAL.json").is_file()
if stage in ["cal","test"]:
    cells=[(name,q) for name,v in CASES.items() if v["split"]==("heldout" if stage=="test" else "calibration")
           for q in LOCK["test_sq" if stage=="test" else "calibration_sq"]]
else:
    cells=[(name,None) for name in CASES]
if len(sys.argv)>2:
    allowed=set(sys.argv[2:])
    assert allowed.issubset(CASES)
    cells=[c for c in cells if c[0] in allowed]
def job_id(case,q):
    return f"job_{stage}_{case}"+("" if q is None else f"_sq{q}")
done={v["id"] for v in ledger() if v["event"]=="finish" and v["exit_code"]==0}
cells=[c for c in cells if job_id(*c) not in done]
prev=[v for v in ledger() if v["event"]=="start" and v["id"].startswith("job_"+stage+"_")]
def price(name):
    return len(LOCK["calibration_sq"] if CASES[name]["split"]=="calibration" else LOCK["test_sq"]) if stage=="analytic" else 1
previous=sum(price(v["argv"][-1]) if stage=="analytic" else 1 for v in prev)
assert previous+sum(price(n) for n,q in cells)<=caps[stage],(stage,previous,caps[stage])
def batch(lane):
    results=[]
    for name,q in cells[lane::2]:
        ident=job_id(name,q)
        tries=sum(v["id"].startswith(ident) for v in prev)
        if tries: ident+="_retry"+str(tries)
        base=[sys.executable,"-B"]
        if stage=="guest": script=["tools/prepare_guests.py",name]
        elif stage in ("qemu","decode","encode","analytic"): script=["tools/model.py",stage,name]
        else: script=["tools/measure.py",stage,name]+([str(q)] if q is not None else [])
        args=[*base,"record.py","P4",ident,"taskset","-c",str(budget["host_logical_cpus"][lane]),*base,*script]
        result=subprocess.run(args,cwd=RUN,stdout=subprocess.DEVNULL)
        results.append((ident,result.returncode))
        print(ident,result.returncode,flush=True)
    return results
with ThreadPoolExecutor(max_workers=2) as ex:
    rows=list(ex.map(batch,[0,1]))
sys.exit(int(any(code for row in rows for _,code in row)))
