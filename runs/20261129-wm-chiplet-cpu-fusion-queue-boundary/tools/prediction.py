"""Finite-queue transfer and blinded, equal-observation alternatives."""
from bisect import bisect_left
from ctx import *
from forecast import structural, entry, fraction, reference, interpolate, diagnostic
DEV=LOCK["development_seed"]
TEST=LOCK["holdout_seed"]
SIM_METHODS=("sim_inverse","sim_nearest","sim_linear","sim_upper")
def bracket(grid,q):
    i=bisect_left(grid,q)
    if i==0:return grid[0],grid[0]
    if i==len(grid):return grid[-1],grid[-1]
    if grid[i]==q:return q,q
    return grid[i-1],grid[i]
def estimate(values,q):
    lo,hi=bracket(sorted(values),q);a,b=values[lo],values[hi]
    if lo==hi:return dict.fromkeys(SIM_METHODS,a)
    return {"sim_inverse":interpolate(a,b,fraction(1/q,1/lo,1/hi)),
            "sim_linear":interpolate(a,b,fraction(q,lo,hi)),
            "sim_nearest":a if q-lo<hi-q else b,"sim_upper":b}
def collect():
    dev={c["family"]:c for c in read(P2/str(DEV)/"cases.json")}
    target=read(P2/str(TEST)/"cases.json")
    g={q:reference(RAW/f"cal_sq{q}/reference.json") for q in LOCK["cal_sq"]+LOCK["ln_cal_extra"]}
    assert all(set(g[q])=={dev[k]["id"] for k in ("ln_small","ln_full")} for q in LOCK["ln_cal_extra"])
    return dev,target,g
def sim_only():
    dev,target,g=collect();result={}
    for c in target:
        d=dev[c["family"]]; name=d["id"]; scale=c["rows"]/d["rows"]
        values={q:row[name] for q,row in g.items() if name in row}
        result[c["id"]]={str(q):{k:scale*v for k,v in estimate(values,q).items()} for q in LOCK["sq"]}
        for row in result[c["id"]].values():
            row["sim_family"]=row["sim_inverse" if c["family"].startswith("ln") else "sim_upper"]
    return result
def forecast(folder,mode):
    dev,target,g=collect()
    layouts={s:read(folder/f"layout_{mode}_{s}.json") for s in (DEV,TEST)}
    shapes={f:read(folder/f"{mode}_{f}.json")["points"] for f in ("cal_ln","cal_mul")}
    shapes["template_accesses"]={f:layouts[DEV]["cases"][dev[k]["id"]] for f,k in (("cal_ln","ln_small"),("cal_mul","mul_small"))}
    baseline=sim_only();result={}
    for c in target:
        key=c["family"]; cid=c["id"]; d=dev[key]; did=d["id"]; scale=c["rows"]/d["rows"]
        dcounts=layouts[DEV]["cases"][did]; tcounts=layouts[TEST]["cases"][cid]
        observed={q:row[did] for q,row in g.items() if did in row}
        ga,gb=observed[4],observed[32];cadence=gb/sum(dcounts[4:])
        de=lambda q:entry(layouts[DEV]["stack"]["second_miss"],q,cadence)
        te=lambda q:entry(layouts[TEST]["stack"]["second_miss"],q,cadence)
        da={q:structural(d,q,dcounts,shapes) for q in LOCK["sq"]}
        normalized={q:gq-de(q) for q,gq in observed.items()}
        vals={}
        for q in LOCK["sq"]:
            ta=structural(c,q,tcounts,shapes);f=fraction(da[q],da[4],da[32])
            def legacy(correct):
                x,y=(de(4),de(32)) if correct else (0.,0.)
                return ta+scale*interpolate(ga-da[4]-x,gb-da[32]-y,f)+(te(q) if correct else 0.)
            if key.startswith("ln"):
                transferred=estimate(normalized,q)["sim_inverse"]
                value=ta+scale*(transferred-da[q])+te(q)
                off=ta+scale*(estimate(observed,q)["sim_inverse"]-da[q])
            else:
                transferred=None
                value=legacy(True);off=legacy(False)
            vals[str(q)]={"pure":ta+te(q),"fused":value,"no_entry":off,"two_anchor_fused":legacy(True),
                **baseline[cid][str(q)], "target_resource":ta,"development_resource":da[q],"transferred_development_steady":transferred,
                "row_ratio":scale,"shape_fraction":f,"entry_once":te(q),"dev_anchors":list(bracket(sorted(observed),q))}
            assert all(vals[str(q)][k]>0 for k in ("pure","fused","no_entry","two_anchor_fused",*SIM_METHODS))
        result[cid]=vals
    assert len(result)==44 and sum(map(len,result.values()))==220
    return result
def seal():
    z=read(OUT/"predictions_reuse.json"); c=TMP/"cold"
    fs=[CONF/"CHALLENGER.json",CONF/"FORMULA.json",CONF/"ROUND_LOCK.json",CONF/"ARCH.json",R/"manifest.start.json",R/"record.py",OUT/"DEV_INPUT_LINEAGE.json",OUT/"COLD_REBUILD.json",OUT/"predictions_reuse.json",OUT/"BENCH_reuse.json",TMP/"memory",TMP/"row.pattern",GEM]
    fs += [R/"tools"/f for f in ("prediction.py","forecast.py","shape_model.py","sweep.py","layout.py","memory.cpp","suite.c","build_guest.py","whole_o3.py","batch.py","ctx.py","entry_control.py","entry_o3.py","entry_test.py","cold.py","cold_stage.py","compare_anchor.py")]
    fs += [RAW/f"cal_sq{q}"/f for q in LOCK["cal_sq"]+LOCK["ln_cal_extra"] for f in ("reference.json","verified.json")]
    for f in ("cal_ln","cal_mul"):
        fs += [c/"derived"/f/k for k in (f+".ir.gz",f+"_functional.json.gz",f+"_body_uops.tsv.gz","qualified_body_transactions.json.gz","schedule.txt")]
        fs += [OUT/f"reuse_{f}.json"]
    for s in (DEV,TEST):
        fs += [CONF/f"seed{s}.json",OUT/f"layout_reuse_{s}.json",RAW/f"suite{s}/walker",RAW/f"suite{s}/parity.json",P2/str(s)/"cases.json",P2/str(s)/"identity.json",P2/str(s)/"trajectory.json"]
    fs += [c/"tools/continuous_events",OLD/"configs/TIMING.json",ROOT/"runs/20261128-wm-chiplet-p4-concorde-commit-release/configs/SERVICE_AND_RELEASE.json",OLD/"raw/P4/cal_mul/sq4/stdout.log",OLD/"raw/P4/cal_mul/sq32/stdout.log",OUT/"ANCHOR_IDENTITY.json"]
    assert not list(RAW.glob("direct_sq*"))
    save(OUT/"FORECAST_SEAL.json",{"utc":datetime.now(timezone.utc).isoformat(),"holdout_seed":TEST,"development_seed":DEV,"pins":pins(fs),"predictions":z,"diagnostics":diagnostic()})
if __name__=="__main__":seal()

