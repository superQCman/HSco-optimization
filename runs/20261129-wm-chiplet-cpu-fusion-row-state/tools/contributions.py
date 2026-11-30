"""Describe the resource correction the frozen predictor actually applies to its held-out geometry."""
from collections import defaultdict
from ctx import *
def main():
    seal=read(OUT/"FORECAST_SEAL.json");z=seal["predictions"]
    groups=defaultdict(list)
    for c in read(P2/str(LOCK["holdout_seed"])/"cases.json"):
        for key,v in z[c["id"]].items():
            q=int(key);groups[c["family"]].append({"id":c["id"],"q":q,"resource_delta":v["target_resource"]-v["row_ratio"]*v["development_resource"],"entry_once":v["entry_once"],"difference_from_type_rule":v["fused"]-v["sim_family"],"sparse_two_q_delta":v["two_anchor_fused"]-v["two_point_family"]})
    report={}
    for name,sample in groups.items():
        x=[v["resource_delta"] for v in sample]
        report[name]={"count":len(x),"target_minus_scaled_dev_resource_min":min(x),"max":max(x),"exact_zero":sum(v==0 for v in x),
             "nonzero_entry":sum(v["entry_once"]!=0 for v in sample),"model_rule_difference_samples":[{"id":v["id"],"q":v["q"],"cycles":v["difference_from_type_rule"]} for v in sample if abs(v["difference_from_type_rule"])>1e-8],
             "sparse_two_q_max_abs_cycles_vs_type":max(abs(v["sparse_two_q_delta"]) for v in sample)}
    save(OUT/"SEALED_RESOURCE_ATTRIBUTION.json",{"source_forecast":sha(OUT/"FORECAST_SEAL.json"),"groups":report,"scope":"All values are computed from the production forecast only. Positive target-minus-development meaning increased modeled cycle pressure. Exact equality in this benchmark scope can occur with matched shape, layout, warm state."})
if __name__=="__main__":main()

