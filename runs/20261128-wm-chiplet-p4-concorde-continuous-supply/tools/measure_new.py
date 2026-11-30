"""Launch each predeclared held-out detailed reference once and check independent work identity."""
from continuous_inputs import *
def seal_check():
    ev=events();seal=read(OUT/"prediction_seal.json")
    assert seal["no_new_O3_at_seal"] and seal["holdout_count"]==16
    assert all(digest(ROOT/p)==v for p,v in seal["sha256"].items())
    finished=[i for i,e in enumerate(ev) if e["id"]=="supply_prediction_seal" and e.get("exit_code")==0]
    assert len(finished)==1
    started=[i for i,e in enumerate(ev) if e["event"]=="start" and e["id"].startswith("align_")]
    assert not started or finished[0]<min(started)
    return [finished[0],min(started) if started else None]
def run():
    seal_check();m=adapter("replay");par=read(OUT/"serial_input_parity.json");pipe=read(DECODED/"configs/PUBLIC_PIPELINE.json");refs={};bad={}
    for n in HOLD:
        tr=read(tracepath(n))
        for p in profiles("holdout"):
            k=n+"/"+p;job="align_"+n+"_"+p
            starts=[e["id"] for e in events() if e["event"]=="start" and e["id"].startswith("align_")]
            assert (RAW/job).exists() or (job not in starts and len(starts)<LIMIT["max_new_o3_runs"])
            try:
                assert m.collect(n,p)==job
                refs[k]=m.qualify(n,p,job,tr,par[n],pipe)
                print(k,refs[k]["cycles"],refs[k]["retired"],storage(),flush=True)
            except Exception as ex:
                import traceback
                bad[k]={"error":repr(ex),"traceback":traceback.format_exc(),"raw":"raw/P4/"+job}
                print("Qualification exception",k,bad[k]["traceback"],flush=True)
    if bad:write(OUT/"reference_exceptions.json",bad)
    write(OUT/"o3_references.json",refs)
    assert not bad and len(refs)==16,(len(refs),len(bad))
if __name__=="__main__":run()

