from ctx import *
import jsonschema
def retained_files():
    excluded={"manifest.json","raw/P4/prep.console","raw/P4/primary.console","raw/P4/finish.console"}
    for p in sorted(R.rglob("*")):
        if p.is_file() and not p.is_symlink() and TMP not in p.parents and str(p.relative_to(R)) not in excluded:
            yield p
def seal():
    finishes={e["id"]:e["exit_code"] for e in events() if e["event"]=="finish"}
    assert len(finishes)==sum(e["event"]=="start" for e in events()) and all(v==0 for v in finishes.values())
    assert finishes["delivery"]==0 and read(OUT/"AUDIT.json")["all_heldout_points_recomputed"]==220
    for z in ("P2","P4"):jsonschema.validate(read(R/f"phases/{z}/phase_status.json"),read(P3/"configs/task_pack/schemas/phase_status.schema.json"))
    retained=list(retained_files());allocated=sum(p.stat().st_blocks*512 for p in retained)
    scratch=sum(p.stat().st_blocks*512 for p in TMP.rglob("*") if p.is_file() and not p.is_symlink())
    assert allocated+2**20<LOCK["budget"]["storage_retained_B"] and scratch<LOCK["budget"]["storage_scratch_B"]
    save(R/"manifest.json",{"run":R.name,"utc":datetime.now(timezone.utc).isoformat(),"published":{str(p.relative_to(R)):sha(p) for p in retained},
       "retained_allocated_B_before_manifest":allocated,"scratch_allocated_B":scratch,"command_exit_codes":finishes,
       "finalizer":["/usr/bin/python3 -B tools/finalize.py seal","/usr/bin/python3 -B tools/finalize.py check"],"scope":"All raw measurement and timing logs, ledger, files and input provenance. Scratch is left in place; mutable controller stdout is excluded."})
def check():
    m=read(R/"manifest.json")
    assert set(m["published"])=={str(p.relative_to(R)) for p in retained_files()}
    for rel,h in m["published"].items():assert sha(R/rel)==h,rel
    verify(read(R/"manifest.start.json")["pins"]);verify(read(OUT/"FORECAST_SEAL.json")["pins"])
    print("Verified",len(m["published"]),"files and all initial/sealed input digests.")
if __name__=="__main__":
    if sys.argv[1]=="seal":seal()
    elif sys.argv[1]=="check":check()
    else:raise ValueError(sys.argv[1:])

