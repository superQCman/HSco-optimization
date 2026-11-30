"""Blind capacity transfer from two development endpoints; target timing files are never inputs."""
from ctx import *
from layout import stack
SERVICE=ROOT/"runs/20261128-wm-chiplet-p4-concorde-commit-release/configs/SERVICE_AND_RELEASE.json"
SVC=read(SERVICE)
WRITE=[SVC["write_service_cycles"][k] for k in ("l1d","l2","llc","ram")]
STAGE=SVC["stage"]
RELEASE=sum(STAGE[k] for k in ("renameToIEWDelay","iewToCommitDelay","commitToIEWDelay","iewToRenameDelay"))
QS=LOCK["sq"]
def structural(c,q,counts,shapes):
    family="cal_ln" if c["family"].startswith("ln") else "cal_mul"
    template_rows=2 if family=="cal_ln" else 8
    steady=shapes[family][str(q)]["cycles"]
    interval=shapes[family]["32"]["cycles"]/sum(shapes["template_accesses"][family][4:])
    arch=read(CONF/"ARCH.json")["profiles"][f"sq{q}"]
    read_stalls=sum(n*(lat-WRITE[0])/arch["l1d_mshrs"] for n,lat in zip(counts[:4],WRITE))
    # An outstanding write can hide queue credits x steady store spacing; count only excess beyond an L1 hit.
    def exposed(lat):return max(0,lat+RELEASE-(q-1)*interval)
    write_stalls=sum(n*(exposed(lat)-exposed(WRITE[0])) for n,lat in zip(counts[4:],WRITE))
    return steady*c["rows"]/template_rows+read_stalls+write_stalls
def entry(miss,q,cadence):
    return max(0.,WRITE[-1]-WRITE[0]-(q-1)*cadence) if miss else 0.
def reference(path):
    return {item["id"]:item["cycles"] for item in read(path)["rows"]}
def interpolate(a,b,u):return b+(a-b)*u
def fraction(x,a,b):
    # Interpolate within the sampled structural range, allow physically decreasing cost beyond 32.
    return (x-b)/(a-b) if abs(a-b)>1e-8 else 0.
def forecast(mode):
    ls={s:read(OUT/f"layout_{mode}_{s}.json") for s in (106,137)}
    cases={s:read(P2/str(s)/"cases.json") for s in ls}
    dev={c["family"]:c for c in cases[106]}
    shapes={f:read(OUT/f"{mode}_{f}.json")["points"] for f in ("cal_ln","cal_mul")}
    shapes["template_accesses"]={f:ls[106]["cases"][dev[k]["id"]] for f,k in (("cal_ln","ln_small"),("cal_mul","mul_small"))}
    measured={q:reference(RAW/f"cal_sq{q}/reference.json") for q in LOCK["cal_sq"]}
    predictions={}
    for c in cases[137]:
        cid=c["id"];d=dev[c["family"]];did=d["id"];scale=c["rows"]/d["rows"]
        ga,gb=(measured[q][did] for q in (4,32))
        da={q:structural(d,q,ls[106]["cases"][did],shapes) for q in QS}
        cadence=gb/sum(ls[106]["cases"][did][4:])
        dp={q:entry(ls[106]["stack"]["second_miss"],q,cadence) for q in QS}
        tp={q:entry(ls[137]["stack"]["second_miss"],q,cadence) for q in QS}
        rows={}
        for q in QS:
            ta=structural(c,q,ls[137]["cases"][cid],shapes)
            f=fraction(da[q],da[4],da[32])
            inverse=max(0.,min(1.,fraction(1/q,1/4,1/32)))
            nearer=4 if abs(q-4)<abs(q-32) else 32
            calibrated=lambda x,y:ta+scale*interpolate(ga-da[4]-x,gb-da[32]-y,f)
            rows[str(q)]={"pure":ta+tp[q],"fused":calibrated(dp[4],dp[32])+tp[q],
                "no_entry":calibrated(0,0),"sim_inverse":scale*interpolate(ga,gb,inverse),
                "sim_nearest":scale*measured[nearer][did],"target_resource":ta,"development_resource":da[q],
                "row_ratio":scale,"shape_fraction":f,"entry_once":tp[q]}
            assert all(z>0 for k,z in rows[str(q)].items() if k in ("pure","fused","no_entry","sim_inverse","sim_nearest"))
        predictions[cid]=rows
    assert len(predictions)==44 and sum(map(len,predictions.values()))==220
    return predictions
def diagnostic():
    # The earlier matched small development multiply exposed one split stack line.
    f=OLD/"raw/P4/cal_mul"
    def label(q):
        return next(json.loads(l)["cycles"] for l in (f/f"sq{q}/stdout.log").read_text().splitlines() if l.startswith('{"profile"'))
    a,b=label(4),label(32)
    count=read(OLD/"derived/cal_mul/analytical.json")["points"]["32"]["store_uops"]
    ii=b/count;ratio=12/8
    rows={}
    for name,length in (("shared",118),("split",112)):
        argv="/"+"w"*(length-1);info=stack(argv,False)
        assert info["second_miss"]==(name=="split")
        rows[name]={"argv":argv,"stack":info,"forecast":{str(q):{
            "fused":ratio*(b-entry(True,32,ii))+entry(info["second_miss"],q,ii),
            "no_entry":ratio*(a if q==4 else b),"sim_nearest":ratio*(a if q==4 else b)}
            for q in (4,32)}}
    return rows
if __name__=="__main__":
    mode=sys.argv[1]
    vals=forecast(mode)
    if mode=="noreuse":
        assert vals==read(OUT/"FORECAST_SEAL.json")["predictions"]
        save(OUT/"REUSE_PARITY.json",{"identical_prediction_cells":220,"cases":44,"full_rebuilds_per_template":5})
    else:
        files=list((R/"tools").glob("*.py"))+list((R/"tools").glob("*.cpp"))+[
            CONF/"ROUND_LOCK.json",CONF/"ARCH.json",SERVICE,OLD/"configs/TIMING.json",
            OLD/"raw/P4/cal_mul/sq4/stdout.log",OLD/"raw/P4/cal_mul/sq32/stdout.log",
            CON/"tools/continuous_events",TMP/"row.pattern",TMP/"memory"]
        for f in ("cal_ln","cal_mul"):
            files.extend([OUT/f"reuse_{f}.json",OLD/"derived"/f/"schedule.txt"])
            files.extend(ROOT/p for p in read(OLD/"derived"/f/"analytical.json")["input_pins"])
        for s in (106,137):
            files.extend((P2/str(s)/"cases.json",P2/str(s)/"identity.json",P2/str(s)/"trajectory.json",
                 RAW/f"suite{s}/walker",RAW/f"suite{s}/parity.json",OUT/f"layout_reuse_{s}.json"))
        files.extend(RAW/f"cal_sq{q}/reference.json" for q in LOCK["cal_sq"])
        save(OUT/"FORECAST_SEAL.json",{"utc":datetime.now(timezone.utc).isoformat(),"pins":pins(files),
            "predictions":vals,"diagnostics":diagnostic(),"strong_baseline_selection":"minimum blind MAPE among sim_inverse and sim_nearest; no target label in forecasts"})
    print(mode,len(vals),"regions x",len(QS))
