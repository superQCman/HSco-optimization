"""Park only this run's two known Python controllers, current batch, and active gem5 guests."""
import os
import signal
import time
from ctx import *
def identify(p):
    try:
        if p.stat().st_uid!=os.getuid() or (p/"cwd").resolve()!=R:return None
        args=[os.fsdecode(x) for x in (p/"cmdline").read_bytes().split(b"\0") if x]
        if not args:return None
        if args[0]==str(GEM) and "-d" in args:
            d=Path(args[args.index("-d")+1])
            if d.parent==RAW and d.name in [f"direct_sq{q}" for q in LOCK["sq"]] and str(R/"tools/whole_o3.py") in args:return d.name
        if Path(args[0]).name.startswith("python"):
            clean=[a for a in args[1:] if a!="-B"]
            if not clean:return None
            scripts={str(R/"tools"/f):k for f,k in (("batch.py","batch"),("primary.py","primary"),("finish.py","finish"))}
            at=str((R/clean[0]).resolve());role=scripts.get(at)
            if role and (role!="batch" or clean[1:]==["direct"]):return role
    except (OSError,ValueError,IndexError):pass
    return None
def info(p):
    stat=(p/"stat").read_text().rsplit(")",1)[1].split()
    return {"pid":int(p.name),"start_ticks":stat[19],"state":stat[0]}
def processes():
    return [(p,v) for p in Path("/proc").glob("[0-9]*") if (v:=identify(p))]
def main(action):
    receipt=R/"environment/PAUSE_RECEIPT.json"
    if action=="verify":
        seen=read(receipt)
        for row in seen["jobs"]:
            p=Path("/proc")/str(row["pid"]);actual=info(p)
            assert identify(p)==row["role"] and actual["start_ticks"]==row["start_ticks"] and actual["state"] in ("T","t"),row["role"]
        print("verified parked roles:",[x["role"] for x in seen["jobs"]]);return
    assert action=="park" and not receipt.exists()
    found=processes()
    roles={v for _,v in found}
    assert {"batch","primary","finish"}<=roles,sorted(roles)
    start=time.monotonic_ns();jobs=[]
    for p,role in sorted(found,key=lambda it:it[1].startswith("direct_sq")):
        state=info(p)
        if identify(p)!=role:raise ValueError(role)
        os.kill(int(p.name),signal.SIGSTOP);jobs.append({**state,"role":role})
    time.sleep(.18)
    for p,role in processes():
        assert info(p)["state"] in ("T","t"),role
    save(receipt,{"utc":datetime.now(timezone.utc).isoformat(),"monotonic_ns":start,"jobs":jobs,"scope":"Current run only; SIGSTOP preserves simulator and controller memory. Raw batch stopwatch would include suspension; wall-speed acceptance remains pending."})
    print("parked roles:",[x["role"] for x in jobs])
if __name__=="__main__":main(sys.argv[1])

