"""Archive the two paused binaries' matching output prefix once with independent per-run hashes."""
import shutil
from ctx import *
from closeout import C,direction
from statistics import mean
def copy_inputs():
    s=read(C/"STATUS.json");d=C/"raw";d.mkdir()
    stats=read(RAW/"suite151/parity.json")["segment_hashes"]
    paused=[int(k) for k,v in s["coverage"].items() if v["state"]=="parked"]
    live={}
    for q in paused:
        n=s["coverage"][str(q)]["verified"];num=sum(r["bytes"] for r in stats[:n])
        path=RAW/f"direct_sq{q}"
        with (path/"output.bin").open("rb") as f:data=f.read(num)
        assert len(data)==num
        digest=hashlib.sha256(data).hexdigest();name=f"prefix-{digest}.bin"
        if not (d/name).exists():(d/name).write_bytes(data)
        assert sha(d/name)==digest
        off=0
        for ref in stats[:n]:
            b=data[off:off+ref["bytes"]];assert hashlib.sha256(b).hexdigest()==ref["output_sha256"];off+=ref["bytes"]
        shutil.copy2(path/"gem5.log",d/f"sq{q}.log")
        live[q]={"segments":n,"prefix_bytes":num,"prefix_archive":name,"independent_guest_output_sha256":digest,"clock_config":sha(path/"config.ini")}
    for f in ("commands.log","cost_ledger.csv"):shutil.copy2(R/f,d/f)
    for f in ("launches.jsonl","row_launches.jsonl"):shutil.copy2(RAW/f,d/f)
    for q in (4,8):
        for f in ("reference.json","verified.json"):shutil.copy2(RAW/f"direct_sq{q}"/f,d/f"sq{q}_{f}")
    for f in ("PHASE_REPORT.md","phase_status.json"):shutil.copy2(R/"phases/P2"/f,d/("P2_"+f))
    save(d/"PREFIX_EVIDENCE.json",live)
def check():
    import re
    m=read(C/"MANIFEST.json");verify(m["pins"]);s=read(C/"STATUS.json");pred=read(OUT/"FORECAST_SEAL.json")["predictions"]
    verify(read(OUT/"FORECAST_SEAL.json")["pins"]);d=C/"raw"
    cells=list(csv.DictReader((C/"POINTS.csv").open()));pairs=list(csv.DictReader((C/"PAIRS.csv").open()));oracle=read(RAW/"suite151/parity.json")
    lookup={(int(v["sq"]),v["case"]):v for v in cells}
    for key,rec in read(d/"PREFIX_EVIDENCE.json").items():
        q=int(key);buf=(d/rec["prefix_archive"]).read_bytes();assert hashlib.sha256(buf).hexdigest()==rec["independent_guest_output_sha256"]
        log=(d/f"sq{q}.log").read_text();get_tick=lambda line:int(re.search(r"Entering event queue @ (\d+)\.",line)[1])
        lines=log.splitlines();blocks=[i for i,l in enumerate(lines) if l.startswith("ROI ")];pos=0
        for ref,j in zip(oracle["segment_hashes"][:rec["segments"]],blocks):
            expected=lookup[q,ref["id"]];_,rawq,cid,cycles=lines[j].split()
            assert cid==ref["id"] and q==int(rawq) and int(cycles)==int(expected["gem5"]) and get_tick(lines[j+1])-get_tick(lines[j-1])==500*int(cycles)
            bb=buf[pos:pos+ref["bytes"]];assert hashlib.sha256(bb).hexdigest()==ref["output_sha256"];pos+=ref["bytes"]
        assert pos==len(buf)==rec["prefix_bytes"]
    for q in (4,8):
        full=read(d/f"sq{q}_reference.json");vr=read(d/f"sq{q}_verified.json");assert vr["output"]==oracle["cpu_output"] and vr["labels"]==sha(d/f"sq{q}_reference.json")
        for row in full["rows"]:assert (row["end"]-row["begin"])//500==row["cycles"]==int(lookup[q,row["id"]]["gem5"])
    for mth in ("fused","pure","sim_family","sim_upper","two_anchor_fused","two_point_family"):
        vals=[]
        for v in cells:
            f=pred[v["case"]][v["sq"]][mth];assert f==float(v[mth]);vals.append(100*abs(f/int(v["gem5"])-1))
        assert abs(mean(vals)-s["mape_percent"]["all_observed"][mth])<1e-10
        correct=0
        for v in pairs:
            a=lookup[int(v["q1"]),v["case"]];b=lookup[int(v["q2"]),v["case"]]
            answer=direction(int(a["gem5"]),int(b["gem5"]));guess=direction(float(a[mth]),float(b[mth]))
            assert answer==int(v["gem5"]) and guess==int(v[mth]);correct+=answer==guess
        assert correct==s["rank_observed"][mth]
    print("read back",len(cells),"observations,",len(pairs),"classifications,",len(m["pins"]),"file digests")
def seal():
    fs=[f for f in C.rglob("*") if f.is_file() and f.name!="MANIFEST.json"]
    fs.extend([R/"manifest.start.json",OUT/"FORECAST_SEAL.json",OUT/"ROW_FACTORIAL.json",OUT/"ROW_MARKERS.json",OUT/"TRAJECTORIES.json",OUT/"SEALED_CONTRASTS.json",OUT/"SEALED_RESOURCE_ATTRIBUTION.json",
        R/"environment/PAUSE_RECEIPT.json",R/"environment/PAUSE_BOOT.json",R/"environment/MEASUREMENT.json",R/"tools/closeout.py",R/"tools/closeout_report.py",R/"tools/closeout_archive.py",R/"tools/park_current.py",R/"tools/resume_parked.py"])
    save(C/"MANIFEST.json",{"scope":"immutable pause snapshot; numerical reference comes from archived gem5 endpoints, individual native-output hashes and sealed predictions","utc":datetime.now(timezone.utc).isoformat(),"pins":pins(fs),"archived_allocated_bytes_before_manifest":sum(f.stat().st_blocks*512 for f in C.rglob("*") if f.is_file()),"commands":["python3 -B tools/closeout_archive.py snapshot","python3 -B tools/closeout_archive.py check"]})
if __name__=="__main__":
    if sys.argv[1]=="snapshot":copy_inputs();seal()
    check()

