"""Independent reconstruction of the two simulation-only baselines and the paired benefit."""
from itertools import combinations
from statistics import mean
from ctx import *
import jsonschema
def cls(x,y):
    gap=100*(x-y)/max(x,y)
    return 0 if -1<=gap<=1 else (1 if gap>0 else -1)
def main():
    out=read(OUT/"SCORES.json");seal=read(OUT/"FORECAST_SEAL.json")
    dev={r["family"]:r for r in read(P2/"106/cases.json")};targets=read(P2/"137/cases.json")
    qs=LOCK["sq"];blind=LOCK["blind_sq"]
    def refs(role,q):return {r["id"]:r["cycles"] for r in read(RAW/f"{role}_sq{q}/reference.json")["rows"]}
    anchors={q:refs("cal",q) for q in (4,32)};actual={q:refs("direct",q) for q in qs}
    table={};modes=("pure","sim_nearest","sim_inverse","fused")
    for target in targets:
        row=table[target["id"]]={};source=dev[target["family"]];ratio=target["rows"]/source["rows"]
        lo,hi=[anchors[q][source["id"]] for q in (4,32)]
        for q in qs:
            w=min(1,max(0,(32/q-1)/7))
            v=seal["predictions"][target["id"]][str(q)]
            rebuilt={"sim_inverse":ratio*((1-w)*hi+w*lo),"sim_nearest":ratio*(lo if abs(4-q)<abs(q-32) else hi)}
            assert all(abs(v[k]-val)<=1e-8*max(1,abs(val)) for k,val in rebuilt.items())
            row[q]={"gem5":actual[q][target["id"]],**rebuilt,"pure":v["pure"],"fused":v["fused"]}
    baselines={};rank_sets={}
    for k,domain in (("all",qs),("blind",blind)):
        baselines[k]={};rank_sets[k]={}
        for m in modes:
            ape=mean(abs(row[q][m]-row[q]["gem5"])*100/row[q]["gem5"] for row in table.values() for q in domain)
            assert abs(ape-out["groups"][k][m]["mape"])<1e-9
            ok={(cid,q,k2) for cid,row in table.items() for q,k2 in combinations(domain,2)
                if cls(row[q][m],row[k2][m])==cls(row[q]["gem5"],row[k2]["gem5"])}
            assert len(ok)==out["rank"][k][m]["correct"]
            baselines[k][m]={"mape":ape,"correct":len(ok)};rank_sets[k][m]=ok
    m=min(("sim_nearest","sim_inverse"),key=lambda a:baselines["blind"][a]["mape"])
    pre=out["analytical_contribution"];ss=rank_sets["blind"]
    assert (pre["stronger_sim_only"],pre["blind_pairs_fixed"],pre["blind_pairs_lost"])==(m,len(ss["fused"]-ss[m]),len(ss[m]-ss["fused"]))
    fixed={cid:next(t["family"] for t in targets if t["id"]==cid) for cid,q,k in ss["fused"]-ss[m]}
    assert set(fixed.values())=={"mul_full"} and len(fixed)==6
    schema=read(P3/"configs/task_pack/schemas/phase_status.schema.json")
    for p in ("P2","P4"):
        phase=read(R/"phases"/p/"phase_status.json");jsonschema.validate(phase,schema)
        for gate in phase["gates"]:
            for ev in gate["evidence"]:assert sha(R/ev["path"])==ev["sha256"]
    cost=read(OUT/"COSTS.json");counts=cost["actual_starts"]
    assert counts["diagnostic_gem5"]==counts["entry_gem5"]+counts["short_ln_gem5"]+counts["full_ln_gem5"]==8
    assert abs(cost["wall_ratio_conservative"]-cost["routes_wall_s"]["direct_gem5"]/cost["routes_wall_s"]["fusion_with_original_parameter_development_upper_s"])<1e-12
    covered=sum(len(v) for v in table.values());assert covered==220
    save(OUT/"ABLATION_AUDIT.json",{"cells":covered,"pure_and_fused_identical_correct_pair_sets":rank_sets["all"]["pure"]==rank_sets["all"]["fused"],
        "verified_method_summaries":baselines,"all_additional_correct_blind_pairs_from":fixed,"new_blind_pair_regressions":len(ss[m]-ss["fused"]),
        "phase_schemas_and_gate_hashes":["P2","P4"],"clock_ratio_recomputed":cost["wall_ratio_conservative"],
        "semantic_scope":"Independent reconstruction from primary references, original endpoint labels and frozen predictions. No new measurements or model training."})
    print("Whole and blind baseline error, paired rank benefit, phase evidence and both route costs independently checked.")
if __name__=="__main__":main()
