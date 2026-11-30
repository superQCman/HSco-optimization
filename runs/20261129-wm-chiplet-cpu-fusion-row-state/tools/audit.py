"""Independent readback of the forecasts, reference intervals, pair classifications and billing."""
from array import array
from bisect import bisect_left
from itertools import combinations
from math import isclose
from statistics import mean
from ctx import *
def audit():
    seal=read(OUT/"FORECAST_SEAL.json");verify(seal["pins"]);verify(read(R/"manifest.start.json")["pins"])
    qs=LOCK["sq"];dv=LOCK["development_seed"];te=LOCK["holdout_seed"]
    dl=read(OUT/f"layout_reuse_{dv}.json");tl=read(OUT/f"layout_reuse_{te}.json")
    assert not dl["stack"]["second_miss"] and not tl["stack"]["second_miss"]
    def near(a,b):return isclose(a,b,abs_tol=1e-6,rel_tol=2e-12)
    def direction(a,b):return 0 if abs(a-b)<=.01*max(a,b) else (1 if a>b else -1)
    def interp(grid,q):
        keys=sorted(grid)
        a=max((v for v in keys if v<=q),default=keys[0]);b=min((v for v in keys if v>=q),default=keys[-1])
        if a==b:return dict.fromkeys(("inverse","linear","nearest","upper"),grid[a])
        inverse=grid[b]+(grid[a]-grid[b])*(1/q-1/b)/(1/a-1/b)
        linear=grid[a]+(grid[b]-grid[a])*(q-a)/(b-a)
        return {"inverse":inverse,"linear":linear,"nearest":grid[a if q-a<b-q else b],"upper":grid[b]}
    dev={c["family"]:c for c in read(P2/str(dv)/"cases.json")};case=read(P2/str(te)/"cases.json")
    row={n:{q:read(RAW/f"factorial/n{n}/sq{q}/verified.json")["cycles"] for q in LOCK["row_probes"]} for n in LOCK["row_counts"]}
    streams={}
    for q in LOCK["cal_sq"]+LOCK["full_probes"]:
        rr=read(RAW/f"cal_sq{q}/reference.json")
        for z in rr["rows"]:streams.setdefault(z["id"],{})[q]=z["cycles"]
    factor=read(OUT/"factor_layout_reuse.json")
    shapes={n:read(OUT/f"reuse_{n}.json")["points"] for n in ("cal_ln","cal_mul")}
    arch=read(CONF/"ARCH.json");service=read(RUNS/"20261128-wm-chiplet-p4-concorde-commit-release/configs/SERVICE_AND_RELEASE.json")
    lat=[service["write_service_cycles"][k] for k in ("l1d","l2","llc","ram")]
    rel=sum(service["stage"][k] for k in ("renameToIEWDelay","iewToCommitDelay","commitToIEWDelay","iewToRenameDelay"))
    def calc(f,n,counters,q):
        ln=f.startswith("ln");name="cal_ln" if ln else "cal_mul";b=shapes[name][str(q)]
        steady=b["B"]+b["R"]-b["H"];assert near(steady,b["cycles"])
        anchors=dl["cases"][dev["ln_small" if ln else "mul_small"]["id"]]
        gap=shapes[name]["32"]["cycles"]/sum(anchors[4:])
        as_read=sum(v*(lat[i]-lat[0])/arch["profiles"][f"sq{q}"]["l1d_mshrs"] for i,v in enumerate(counters[:4]))
        h=lambda t:max(0,t+rel-(q-1)*gap)
        wr=sum(v*(h(lat[i])-h(lat[0])) for i,v in enumerate(counters[4:]))
        return steady*n/(2 if ln else 8)+as_read+wr
    ref={}
    for q in qs:
        path=RAW/f"direct_sq{q}"; labels=read(path/"reference.json");vr=read(path/"verified.json")
        assert vr["labels"]==sha(path/"reference.json") and vr["output"]==sha(RAW/f"suite{te}/cpu_output.bin")
        assert vr["sq"]==labels["sq"]==q and len(labels["rows"])==len(case)
        ref[q]={z["id"]:(z["end"]-z["begin"])/500 for z in labels["rows"]}
        assert all(ref[q][z["id"]]==z["cycles"] for z in labels["rows"])
    data=list(csv.DictReader((OUT/"POINTS.csv").open())); pairs=list(csv.DictReader((OUT/"PAIRS.csv").open()))
    assert len(data)==396 and len(pairs)==990
    by={(r["case"],int(r["sq"])):r for r in data}; pp={(r["case"],int(r["q1"]),int(r["q2"])):r for r in pairs}
    result=read(OUT/"SCORES.json");rows=[];nrank=0
    methods=("pure","fused","no_entry","no_reuse","sim_inverse","sim_linear","sim_upper","sim_nearest","sim_family","two_anchor_fused","two_point_family","two_point_inverse","without_exact16","row_scaled")
    sums={q:{m:0 for m in (*methods,"gem5")} for q in qs}; abs_err={m:[] for m in methods};blind_err={m:[] for m in methods}
    for c in case:
        cid=c["id"];k=c["family"];n=c["rows"];ln=k.startswith("ln");short=k in ("ln_small","ln_mid")
        d=dev["ln_small" if short else k]; dn=n if short else d["rows"]
        dcount=factor[str(n)] if short else dl["cases"][d["id"]];tc=tl["cases"][cid]
        g=row[n] if short else streams[d["id"]];scale=n/dn
        dc={q:calc(k,dn,dcount,q) for q in qs};lo,hi=dc[4],dc[32]
        for q in qs:
            out=by[cid,q];p=seal["predictions"][cid][str(q)];obs=ref[q][cid];assert int(out["gem5"])==obs
            x=interp(g,q);two=interp({a:g[a] for a in (4,32)},q)
            t=calc(k,n,tc,q);fraction=(dc[q]-hi)/(lo-hi) if abs(lo-hi)>1e-8 else 0
            anchors=t+scale*(g[32]-hi+(g[4]-lo-g[32]+hi)*fraction)
            full=t+scale*(x["inverse"]-dc[q]) if ln else anchors
            shadow=t+scale*(interp({a:v for a,v in g.items() if a!=16},q)["inverse"]-dc[q]) if ln else full
            if ln:
                lg=row[2] if short else g; ld=dl["cases"][d["id"]]; ll=d["rows"]
                old=t+n/ll*(interp({a:v for a,v in lg.items() if a!=16},q)["inverse"]-calc(k,ll,ld,q))
            else:old=full
            expected={"pure":t,"fused":full,"no_entry":full,"no_reuse":full,"two_anchor_fused":anchors,"row_scaled":old,"without_exact16":shadow,"two_point_family":scale*two["inverse" if ln else "upper"],"two_point_inverse":scale*two["inverse"],"sim_family":scale*x["inverse" if ln else "upper"],**{"sim_"+m:scale*v for m,v in x.items()}}
            assert near(dc[q],p["development_resource"]) and near(t,p["target_resource"])
            for m,z in expected.items():
                assert near(z,float(out[m])) and near(z,p["fused" if m=="no_reuse" else m]),(cid,q,m,z,out[m])
                e=100*abs(z/obs-1);abs_err[m].append(e)
                if q in LOCK["blind_sq"]:blind_err[m].append(e)
                sums[q][m]+=z
            sums[q]["gem5"]+=obs
        for a,b in combinations(qs,2):
            pair=pp[cid,a,b]
            for m in ("gem5",*methods):
                da=direction(float(by[cid,a][m]),float(by[cid,b][m]))
                assert da==int(pair[m])
            nrank+=int(pair["fused"]==pair["gem5"])
    for m in methods:
        assert near(mean(abs_err[m]),result["groups"]["all"][m]["mape"]) and near(mean(blind_err[m]),result["groups"]["blind"][m]["mape"])
    assert nrank==result["rank"]["all"]["fused"]["correct"]
    win=list(csv.DictReader((OUT/"PROJECTED_PAIRS.csv").open()));assert len(win)==15
    for v in win:
        a,b=int(v["q1"]),int(v["q2"])
        for m in ("gem5",*methods):assert direction(sums[a][m],sums[b][m])==int(v[m])
    cost=read(OUT/"COSTS.json");t=cost["routes_s"]
    fixed=sum(sum(cost[k2].values()) for k2 in ("common_s","dev_s","historical_shared_s"))
    total=fixed+sum(cost["production_model_s"].values())+sum(cost["historical_structure_s"].values())+sum(v["actual_wall_s"] for v in cost["original_training_jobs"])+cost["seal_s"]
    assert near(total,t["fused_cold"]) and near(t["direct"],sum(cost["common_s"].values())+cost["direct_batch_s"]) and near(t["direct"]/total,cost["raw_speedup"])
    archives=read(OUT/"ROW_MARKERS.json")["partitions"]
    for n,qs_ in archives.items():
        for q,d in qs_.items():assert sum(d["interval_cycles"])==row[int(n)][int(q)]
    return {"heldout_cells":len(data),"independent_forecasts_per_cell":len(methods),"ROI_pairs":len(pairs),"sum_pairs":len(win),"full_ranks_correct":nrank,"factorial_records":sum(map(len,row.values())),"verified_passive_marker_series":sum(map(len,archives.values())),"charge_recomputed_s":total,"all_heldout_labels_and_points_verified":True}
if __name__=="__main__":
    value=audit()
    if "--check" in sys.argv:assert value==read(OUT/"AUDIT.json")
    else:save(OUT/"AUDIT.json",value)
    print(value)

