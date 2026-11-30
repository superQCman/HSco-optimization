"""Independent target labels, prespecified group scores, and paired ablation decisions."""
from collections import Counter
from itertools import combinations
from math import ceil
from statistics import mean
from ctx import *
METHODS=("pure","sim_inverse","sim_nearest","sim_linear","sim_upper","sim_family","two_anchor_fused","no_entry","fused","no_reuse")
def export(p,rows):
    with p.open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def direction(a,b,tau=.01):
    assert a>0 and b>0
    if abs(a-b)<=tau*max(a,b):return 0
    return 1 if a>b else -1   # positive means larger capacity was faster.
def metrics(rows):
    ans={"n":len(rows)}
    for m in METHODS:
        errs=sorted(100*abs(r[m]/r["gem5"]-1) for r in rows)
        ans[m]={"mape":mean(errs),"p95":errs[ceil(.95*len(errs))-1],"max":max(errs)}
    return ans
def ranks(data):
    pairs=[]
    for x,y in combinations(LOCK["sq"],2):
        a,b=data[x],data[y]
        item={"case":a["case"],"family":a["family"],"q1":x,"q2":y,"blind":x in LOCK["blind_sq"] and y in LOCK["blind_sq"],
              "any_blind":x in LOCK["blind_sq"] or y in LOCK["blind_sq"]}
        for m in ("gem5",*METHODS):
            item[m]=direction(a[m],b[m]);item[m+"_exact"]=direction(a[m],b[m],0)
            item[m+"_difference_pct"]=100*(a[m]-b[m])/max(a[m],b[m])
        pairs.append(item)
    return pairs
def rank_metrics(rows):
    d={"pairs":len(rows),"real_ties":sum(r["gem5"]==0 for r in rows)}
    for m in METHODS:
        d[m]={"correct":sum(r[m]==r["gem5"] for r in rows),"ties_correct":sum(r["gem5"]==r[m]==0 for r in rows),
              "material_correct":sum(r["gem5"]==r[m]!=0 for r in rows),"exact_correct":sum(r["gem5_exact"]==r[m+"_exact"] for r in rows)}
    return d
def entry_report():
    raw=read(OUT/"ENTRY_REFERENCE.json");r={}
    term=read(OUT/"ENTRY_TERM_OFF.json");assert term["depends_on_seal"]==sha(OUT/"FORECAST_SEAL.json")
    for n,rows in raw.items():
        g4,g32=[rows[str(q)]["cycles"] for q in (4,32)]
        s={"observed":direction(g4,g32),"cycles_4_32":[g4,g32],"matched_geometry":all(v["layout_matches"] and v["miss_matches"] for v in rows.values())}
        for m in ("fused","no_entry"):
            p=[rows[str(q)]["sealed_predictions"][m] for q in (4,32)]
            s[m]={"direction":direction(*p),"mape":50*(abs(p[0]/g4-1)+abs(p[1]/g32-1)),"cycles_4_32":p}
        p=[term["prediction"][n][str(q)] for q in (4,32)]
        s["target_term_off"]={"direction":direction(*p),"mape":50*(abs(p[0]/g4-1)+abs(p[1]/g32-1)),"cycles_4_32":p}
        r[n]=s
    return r
def main():
    s=read(OUT/"FORECAST_SEAL.json");verify(s["pins"]);ev=events()
    assert next(i for i,v in enumerate(ev) if v["id"]=="seal" and v["event"]=="finish" and not v["exit_code"])<next(i for i,v in enumerate(ev) if v["id"]=="direct" and v["event"]=="start")
    for mode in ("reuse","noreuse"):
        assert read(OUT/f"BENCH_{mode}.json")["all_prediction_cells"]==220
    c=read(P2/"139/cases.json"); labels={};pred=s["predictions"]
    digest=read(RAW/"suite139/parity.json")["cpu_output"]
    for q in LOCK["sq"]:
        d=RAW/f"direct_sq{q}";vr=read(d/"verified.json");ref=read(d/"reference.json")
        assert vr["output"]==digest and vr["labels"]==sha(d/"reference.json") and vr["sq"]==q
        assert ref["period_ps"]==500 and [v["id"] for v in ref["rows"]]==[z["id"] for z in c]
        assert all(v["end"]>v["begin"] and v["end"]-v["begin"]==v["cycles"]*500 for v in ref["rows"])
        labels[q]={v["id"]:v["cycles"] for v in ref["rows"]}
    rows=[];pairs=[]
    for item in c:
        cid=item["id"];data={}
        for q in LOCK["sq"]:
            v=pred[cid][str(q)]
            r={"case":cid,"step":item["step"],"source_event":item["event"],"family":item["family"],"rows":item["rows"],
               "sq":q,"blind":q in LOCK["blind_sq"],"gem5":labels[q][cid]}
            for m in METHODS:r[m]=v["fused" if m=="no_reuse" else m]
            rows.append(r);data[q]=r
        pairs+=ranks(data)
    projected={q:{"case":"all_44","family":"projected_sum",**{m:sum(r[m] for r in rows if r["sq"]==q) for m in ("gem5",*METHODS)}} for q in LOCK["sq"]}
    window_pairs=ranks(projected);export(OUT/"POINTS.csv",rows);export(OUT/"PAIRS.csv",pairs);export(OUT/"PROJECTED_PAIRS.csv",window_pairs)
    select=lambda fn:[r for r in rows if fn(r)]
    groups={"all":metrics(rows),"blind":metrics(select(lambda r:r["blind"]))}
    for family in ("ln","mul","ln_small","mul_small","ln_full","mul_full"):
        grp=select(lambda r:r["family"].startswith(family));groups[family]=metrics(grp);groups["blind_"+family]=metrics([r for r in grp if r["blind"]])
    for q in LOCK["sq"]:
        cap=select(lambda r:r["sq"]==q)
        groups["sq"+str(q)]=metrics(cap)
        for family in ("ln_full","ln_small","mul_full","mul_small"):
            groups[f"sq{q}_{family}"]=metrics([r for r in cap if r["family"]==family])
    for step in sorted({r["step"] for r in rows}):groups["step"+str(step)]=metrics(select(lambda r:r["step"]==step))
    sub=[p for p in pairs if p["blind"]]
    score={k:rank_metrics(v) for k,v in (("all",pairs),("blind",sub),("projected",window_pairs),("any_blind",[p for p in pairs if p["any_blind"]]))}
    for family in ("ln","mul","ln_small","mul_small","ln_full","mul_full"):
        score["blind_"+family]=rank_metrics([p for p in sub if p["family"].startswith(family)])
    winner=min(("sim_inverse","sim_nearest","sim_linear","sim_upper"),key=lambda m:groups["blind"][m]["mape"])
    gain=groups["blind"][winner]["mape"]-groups["blind"]["fused"]["mape"]
    corrected=[p for p in sub if p[winner]!=p["gem5"] and p["fused"]==p["gem5"]]
    regressed=[p for p in sub if p[winner]==p["gem5"] and p["fused"]!=p["gem5"]]
    accuracy=all(groups[k]["fused"]["mape"]<=5 for k in ("all","blind","ln","mul","blind_ln","blind_mul"))
    ranking=all(score[k]["fused"]["correct"]==score[k]["pairs"] for k in ("all","projected")) and 0<score["all"]["real_ties"]<score["all"]["pairs"]
    entry=entry_report()
    entry_ok=all(v["matched_geometry"] and v["fused"]["direction"]==v["observed"] for v in entry.values()) and {v["observed"] for v in entry.values()}=={0,1}
    ablation={"stronger_sim_only":winner,"blind_gain_pp":gain,"blind_pairs_fixed":len(corrected),"blind_pairs_lost":len(regressed),
        "pass":gain>=.5 or (len(corrected)>=1 and not regressed)}
    mismatch=Counter((p["family"],str(p["q1"])+"/"+str(p["q2"])) for p in pairs if p["fused"]!=p["gem5"])
    result={"coverage":{"seed":139,"steps_sampled":sorted({r["step"] for r in rows}),"regions":len(c),"cases":len(rows),"blind_cases":sum(r["blind"] for r in rows),
         "all_pairs":len(pairs),"blind_capacity_pairs":len(sub),"projected_pairs":len(window_pairs),"family_counts":dict(Counter(i["family"] for i in c))},
        "accuracy_pass":accuracy,"direction_pass":ranking,"entry_pass":entry_ok,"analytical_contribution":ablation,
        "groups":groups,"rank":score,"projected_cycles":projected,"entry":entry,
        "misranked_by_family_and_pair":[[list(k),n] for k,n in mismatch.most_common()]}
    assert len(rows)==220 and len(pairs)==440 and len(sub)==132
    paired=[]
    for group,sample in (("all",pairs),("blind",sub),("projected",window_pairs),*((k,[r for r in sub if r["family"]==k]) for k in ("ln_small","ln_full","mul_small","mul_full"))):
        for m in METHODS:
            paired.append({"group":group,"removed_or_alternative":m,"total":len(sample),"both_correct":sum(p[m]==p["fused"]==p["gem5"] for p in sample),
                "fusion_only_correct":sum(p[m]!=p["gem5"] and p["fused"]==p["gem5"] for p in sample),"alternative_only_correct":sum(p[m]==p["gem5"] and p["fused"]!=p["gem5"] for p in sample),
                "both_wrong":sum(p[m]!=p["gem5"] and p["fused"]!=p["gem5"] for p in sample)})
    export(OUT/"PAIRED_ABLATIONS.csv",paired)
    candidates=("sim_inverse","sim_nearest","sim_linear","sim_upper","sim_family")
    best=min(candidates,key=lambda m:groups["blind"][m]["mape"])
    delta=groups["blind"][best]["mape"]-groups["blind"]["fused"]["mape"]
    best_pair=next(v for v in paired if v["group"]=="blind" and v["removed_or_alternative"]==best)
    result["analytical_challenge"]={"best":best,"blind_gain_pp":delta,**best_pair,"pass":delta>=0.5 or (best_pair["fusion_only_correct"]>0 and best_pair["alternative_only_correct"]==0)}
    result["all_sim_only_meeting_primary_quality"]=[m for m in candidates
        if all(groups[k][m]["mape"]<=5 for k in ("all","blind","ln","mul","blind_ln","blind_mul")) and all(score[k][m]["correct"]==score[k]["pairs"] for k in ("all","projected"))]
    save(OUT/"SCORES.json",result)
    print("overall MAPE",groups["all"]["fused"]["mape"],"blind",groups["blind"]["fused"]["mape"],
          "rank",score["all"]["fused"]["correct"],"/",score["all"]["pairs"],"stack",entry_ok,ablation)
if __name__=="__main__":main()
