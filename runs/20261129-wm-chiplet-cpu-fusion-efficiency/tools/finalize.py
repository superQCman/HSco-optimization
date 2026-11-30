"""Pin all retained study artifacts after record.py closes the final research command."""
from ctx import *
def files():
    excluded={"manifest.json","raw/P4/continuation.log"}
    for p in sorted(R.rglob("*")):
        if p.is_file() and not p.is_symlink() and TMP not in p.parents and str(p.relative_to(R)) not in excluded:
            yield p
def main():
    index=R/"manifest.json"
    if sys.argv[1]=="seal":
        ev=events();ends={z["id"]:z["exit_code"] for z in ev if z["event"]=="finish"}
        assert len([z for z in ev if z["event"]=="start"])==len(ends)
        assert ends["delivery"]==0 and all(v==0 or k=="gpu_check" for k,v in ends.items())
        version=read(OUT/"SCORES.json")
        assert version["coverage"]["cases"]==220 and read(OUT/"AUDIT.json")["ordering_recomputed"]==440
        retained=sum(p.stat().st_blocks*512 for p in files())
        scratch=sum(p.stat().st_blocks*512 for p in TMP.rglob("*") if p.is_file() and not p.is_symlink())
        assert retained+1024**2<LOCK["budget"]["storage_retained_B"] and scratch<LOCK["budget"]["storage_scratch_B"]
        save(index,{"run":R.name,"assembled":datetime.now(timezone.utc).isoformat(),"start_manifest_sha256":sha(R/"manifest.start.json"),
            "retained_file_sha256":{str(p.relative_to(R)):sha(p) for p in files()},"retained_allocated_B_before_manifest":retained,
            "scratch_allocated_B":scratch,"outer_recorder_exit_codes":ends,"validation":"tools/finalize.py check",
            "technical_scope":"Pinned run deliverables and raw measurements. Temporary compiler work and changing monitor stdout are excluded; cold reconstruction proofs and input lineage are retained."})
    else:
        j=read(index)
        for f,h in j["retained_file_sha256"].items():assert sha(R/f)==h,f
        verify(read(R/"manifest.start.json")["input_pins"]);verify(read(OUT/"FORECAST_SEAL.json")["pins"])
        print("Verified",len(j["retained_file_sha256"]),"retained members, initial and forecast input manifests.")
if __name__=="__main__":main()
