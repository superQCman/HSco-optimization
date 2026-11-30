"""Preserve the Concorde backend and isolate the causal contribution from instruction supply."""
from continuous_inputs import *
import front_model as front
from capture import groups
from integrate import prepare
from release_model import hardware_input
from concorde_model import windows
from time import perf_counter_ns
import math
def historical():
    old=read(S/"derived/predictions.json");detail=read(S/"derived/resource_windows.json.gz")
    intervened=read(T/"derived/intervention_predictions.json.gz")
    result={}
    for k,v in old.items():
        n,p,*ext=k.split("/");idx=condition(n,p,code=bool(ext))["key"]
        result[idx]={"B":detail[k]["back_total_including_credit_and_writes"],"previous_cpi":v["methods"]["primary"],"origin":str(S.name)+"/"+k}
    for r in intervened.values():
        c=r["cell"];k=condition(c["program"],c["profile"],c["code"],c["table"],c["div"])["key"]
        val={"B":r["window_detail"]["back_total_including_credit_and_writes"],"previous_cpi":r["cpi"],"origin":str(T.name)+"/"+c["id"]}
        if k in result:assert all(math.isclose(result[k][f],val[f],abs_tol=1e-10) for f in ("B","previous_cpi"))
        result[k]=val
    return result
def fresh():
    par=read(OUT/"serial_input_parity.json");archs=read(SETTINGS)["profiles"];c=read(ARCH);pipe=read(DECODED/"configs/PUBLIC_PIPELINE.json")
    fcfg=read(CONF/"TIMING.json")["fetch"];hit=read(CONF/"CACHE_SERVICE.json");svc=read(RELEASE/"configs/SERVICE_AND_RELEASE.json")
    svc["resident_read_cycles"]=hit["resident_ready_hit_cycles"];weights=read(BASE/"derived/calibration.json")["coefficients"]
    result={};times={};details={}
    for n in HOLD:
        tick=perf_counter_ns();tr=read(tracepath(n));body=list(groups(OUT/(n+"_body_uops.tsv.gz")))[:len(tr["instructions"])]
        assert len(body)==par[n]["body_macros"] and [g[0][0] for g in body]==[r["pc"] for r in tr["instructions"]]
        br=read(OUT/(n+"_body_branches.json.gz"));w=windows(len(body),PLAN["primary"]["window"]);loadNs=perf_counter_ns()-tick;times[n]={}
        for cache in PLAN["holdout"]["caches"]:
            start=perf_counter_ns();ps=[f"{cache}_q{q}" for q in PLAN["holdout"]["queues"]];arch=archs[ps[0]]
            table,loads,slices,levels=prepare(tr,body,arch,c,pipe,hit);hw=hardware_input(tr,body,arch,c,pipe)
            assert hw[1]==set(loads)
            hot=table["all_l1"][0];plain,_=front.packet_schedule(tr,body,hot,br,w,fcfg,svc["resident_read_cycles"],False)
            red,controls=front.packet_schedule(tr,body,hot,br,w,fcfg,svc["resident_read_cycles"],True)
            assert controls["misredirects"]==sum(row[7] for row in br)
            cold,dram,seq,static=front.instruction_services(tr,arch,c,fcfg,w,None)
            assert sum(dram)==levels.get("ram",0)
            ext={k:(ops,{**limits,**static["legacy_bounds"]}) for k,(ops,limits) in table.items()};assert ext==table
            shared=perf_counter_ns()-start;point_times={}
            for p in ps:
                start=perf_counter_ns();k=n+"/"+p
                forecasts,resource=front.point(ext,front.reduced_table(ext),loads,slices,levels,hw,archs[p],svc,weights,len(body),(plain,red,cold,dram))
                point_times[p]=perf_counter_ns()-start
                result[k]={"B":resource["back_total_including_credit_and_writes"],"previous_cpi":forecasts["primary"],"origin":"fresh_fixed_backend"}
                details[k]=resource
            times[n][cache]={"shared_prep_ns":shared,"point_all_prior_heads_ns":point_times,"one_time_read_and_decode_ns":loadNs}
            print(n,cache,"B cycles",[round(result[n+'/'+p]["B"],2) for p in ps],flush=True)
    return result,times,details
def run():
    tag=sys.argv[1];assert not any(e["id"].startswith("align_") for e in events())
    checkhash=read(RUN/"environment/source_hashes.json");assert all(digest(ROOT/p)==v for p,v in checkhash.items())
    a=historical();b,tt,details=fresh();a.update(b)
    comp=read(OUT/("schedules_"+tag+".json.gz"));cases=read(CONF/"CASES.json");meta=read(OUT/"serial_input_parity.json");arch=read(SETTINGS)["profiles"]
    result={}
    for cell in cases:
        k=cell["key"];n=cell["program"];m=meta[n]["body_macros"];base=a[k];sc=comp[k];r=sc["0"]["cycles"];h=sc["1"]["cycles"]
        cycle=base["B"]+r-h
        assert cycle>0 and h>0 and r>0
        heads={"primary":cycle/m,"standalone":r/m,"backend":base["B"]/m,"previous":base["previous_cpi"]}
        if "2" in sc:heads["reset"]=(base["B"]+sc["2"]["cycles"]-sc["3"]["cycles"])/m
        result[k]={"case":cell,"body_macros":m,"reference_retirement_expected":m+3,"methods":heads,"B":base["B"],"R":r,"H":h,"exposed":r-h,
            "primary_cycles":cycle,"standalone_marker_cpi":r/(m+3),"B_origin":base["origin"],"arch_sha256":identity(arch[cell["profile"]])}
    assert set(comp)==set(a)==set(result)
    write(OUT/"new_backend_details.json.gz",details);write(OUT/"prediction_times.json",tt);write(OUT/"predictions.json",result)
    from datetime import datetime,timezone
    files=[*sorted((RUN/"tools").glob("*.py")),*sorted((RUN/"tools").glob("*.cc")),*sorted((RUN/"tools").glob("*.cpp")),
        RUN/"tools/continuous_events",RUN/"tools/access_probe.so",*sorted(CONF.glob("*")),OUT/"predictions.json",OUT/"prediction_times.json",
        RUN/"environment/source_hashes.json",OUT/"serial_input_parity.json",OUT/"new_backend_details.json.gz",OUT/("schedules_"+tag+".json.gz"),
        S/"derived/resource_windows.json.gz",S/"derived/predictions.json",T/"derived/intervention_predictions.json.gz",BASE/"derived/calibration.json",
        *[OUT/(n+".ir.gz") for n in DEV+HOLD],*[OUT/(n+"_body_branches.json.gz") for n in HOLD],*[OUT/(n+"_body_uops.tsv.gz") for n in HOLD],*[elf(n) for n in HOLD],*[tracepath(n) for n in HOLD]]
    assert not any(e["id"].startswith("align_") for e in events())
    write(OUT/"prediction_seal.json",{"utc":datetime.now(timezone.utc).isoformat(),"version":tag,"holdout_count":len(b),"development_count":len(a)-len(b),"new_fits":0,
        "no_new_O3_at_seal":True,"sha256":{str(p.relative_to(ROOT)):digest(p) for p in files if p.is_file()}})
    print("Sealed",len(result),"fixed forecasts, 16 blind",flush=True)
if __name__=="__main__":run()

