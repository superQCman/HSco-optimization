"""Score all predeclared held-out cells and configurations, including small and tied differences."""
from math import ceil
from statistics import mean
from paths import *

def export(path,items):
    with path.open("x",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(items[0]))
        writer.writeheader();writer.writerows(items)

def signed(x):
    return int(x>0)-int(x<0)

def direction(a,b,threshold):
    pct=100*(b-a)/max(a,b)
    return signed(pct) if abs(pct)>threshold else 0

def metrics(items):
    result={"n":len(items)}
    for key in ("pure","fused","sample_only"):
        errors=sorted(abs(i[key+"_signed_pct"]) for i in items)
        result[key]={"mape_pct":mean(errors),"p95_ape_pct":errors[ceil(.95*len(errors))-1],"max_ape_pct":max(errors)}
    return result

seal=read(OUT/"PREDICTION_SEAL.json")
verify(seal["input_pins"])
ev=ledger()
sealed=next(i for i,r in enumerate(ev) if r["id"]=="seal_predictions" and r["event"]=="finish" and r["exit_code"]==0)
assert all(i>sealed for i,r in enumerate(ev) if r["id"].startswith("job_test_"))
records=[]
ranks=[]
for name,case in CASES.items():
    if case["split"]!="heldout":continue
    sq={}
    for q in LOCK["test_sq"]:
        point=seal["predictions"][name][str(q)]
        actual=read(RAW/name/f"sq{q}"/"evidence.json")
        a=actual["cycles"]
        k=LOCK["anchor_for_sq"][str(q)]
        assert actual["role"]=="test" and point["anchor_sq"]==k and a>0
        parent=CASES[point["anchor"]]
        ref=read(RAW/parent["id"]/f"sq{k}"/"evidence.json")
        assert case["seed"]!=parent["seed"] and a==int(a)
        ana=read(OUT/name/"analytical.json")["points"][str(q)]
        baseline=read(OUT/parent["id"]/"analytical.json")["points"][str(k)]
        assert point["pure"]==ana["B"]+ana["R"]-ana["H"] and ref["cycles"]==point["anchor_gem5"]
        fused=ana["cycles"]+case["rows"]/parent["rows"]*(ref["cycles"]-baseline["cycles"])
        assert fused==point["fused"] and actual["matched_region_macros"]==ana["region_macros"] and actual["matched_store_uops"]==ana["store_uops"]
        row={"case":name,"seed":case["seed"],"event":case["event"],"family":case["family"],"rows":case["rows"],"sq":q,"gem5":a,
             "gem5_target_us":a/2000,"pure":point["pure"],"fused":fused,"sample_only":point["sample_only"],
             "max_physical_sq":actual["max_physical_sq"],"cycles_with_sq_full":actual["cycles_with_sq_full"],
             "gem5_process_s":actual["gem5_wall_s"],"gem5_body_host_s":actual["simulated_body_host_s"]}
        for key in ("pure","fused","sample_only"):
            row[key+"_signed_pct"]=100*(row[key]-a)/a
        records.append(row);sq[q]=row
    for q1,q2 in LOCK["acceptance"]["rank_pairs"]:
        a,b=sq[q1],sq[q2]
        exact=direction(a["gem5"],b["gem5"],0)
        predicted=direction(a["fused"],b["fused"],0)
        material=direction(a["gem5"],b["gem5"],1)
        predicted_material=direction(a["fused"],b["fused"],1)
        ranks.append({"case":name,"from_sq":q1,"to_sq":q2,"reference_delta":b["gem5"]-a["gem5"],
            "fused_delta":b["fused"]-a["fused"],"pure_delta":b["pure"]-a["pure"],"ref_gap_pct_slower":100*(b["gem5"]-a["gem5"])/max(b["gem5"],a["gem5"]),
            "actual_exact_sign":exact,"pred_exact_sign":predicted,"exact_ok":exact==predicted,
            "actual_band_sign":material,"pred_band_sign":predicted_material,"band_ok":material==predicted_material})
assert len(records)==12 and len(ranks)==12 and len({(r["case"],r["sq"]) for r in records})==12
export(OUT/"HOLDOUT_CYCLES.csv",records);export(OUT/"CAPACITY_RANK.csv",ranks)
by_family={f:metrics([r for r in records if r["family"]==f]) for f in ("layernorm","multiply")}
by_q={q:metrics([r for r in records if r["sq"]==q]) for q in LOCK["test_sq"]}
by_case={n:metrics([r for r in records if r["case"]==n]) for n,c in CASES.items() if c["split"]=="heldout"}
all_metrics=metrics(records)
acc=all(m["fused"]["mape_pct"]<=5 for m in [all_metrics,*by_family.values(),by_q[48]]) and all_metrics["fused"]["mape_pct"]<all_metrics["pure"]["mape_pct"]
material=[r for r in ranks if r["actual_band_sign"]]
directions=bool(material) and all(r["band_ok"] for r in ranks)
save(OUT/"ACCEPTANCE.json",{"accuracy_pass":acc,"rank_pass":directions,"local_admission":bool(acc and directions),
    "overall":all_metrics,"by_family":by_family,"by_sq":by_q,"by_case":by_case,
    "exact_rank_correct":sum(r["exact_ok"] for r in ranks),"rank_count":len(ranks),
    "material_pairs":len(material),"material_correct":sum(r["band_ok"] for r in material),
    "within_band_pairs":len(ranks)-len(material),"band_correct":sum(r["band_ok"] for r in ranks),
    "max_error_case":max(records,key=lambda r:abs(r["fused_signed_pct"])),
    "reference_usage":{"develop_seed":106,"heldout_seed":119,"simulated_calibration_cells":4,"scoring_only_full_simulations":12},
    "scope":"One held-out scenario, four segments, two known warm-cache kernel families, one wholly unseen SQ. Full CPU window, silicon calibration and DSE runtime remain unverified."})
print("MAPE",all_metrics,"directions material",len(material),sum(r["band_ok"] for r in material),"all band",sum(r["band_ok"] for r in ranks),flush=True)
