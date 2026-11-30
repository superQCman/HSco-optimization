"""Rescore the previous sealed Walker seed as historical context while the new independent reference is running."""
from itertools import combinations
from statistics import mean
from ctx import *
def classify(a,b):
    return 0 if abs(a-b)<=.01*max(a,b) else (1 if a>b else -1)
def main():
    p=OLD/"derived/HOLDOUT_CYCLES.csv";s=read(OLD/"derived/PREDICTION_SEAL.json")
    with p.open() as f:rows=list(csv.DictReader(f))
    assert len(rows)==12
    r={}
    for m in ("pure","sample_only","fused"):
        a=[];blind=[];correct=0;central=0
        for row in rows:
            n,q=row["case"],row["sq"];v=float(row[m]);assert v==s["predictions"][n][q][m]
            ref=read(OLD/"raw/P4"/n/f"sq{q}/evidence.json")["cycles"]
            assert ref==int(row["gem5"])
            a.append(100*abs(v/ref-1))
            if q=="48":blind.append(a[-1])
        for n in {row["case"] for row in rows}:
            for x,y in combinations([z for z in rows if z["case"]==n],2):
                real=classify(int(x["gem5"]),int(y["gem5"]));pred=classify(float(x[m]),float(y[m]))
                correct+=real==pred;central+=real==pred and real!=0
        r[m]={"mape":mean(a),"blind48_mape":mean(blind),"pairs_correct":correct,"material_correct":central,"pair_count":12}
    save(OUT/"HISTORICAL_ABLATION.json",{"seed":119,"role":"previous experiment only","source_sha256":sha(p),
           "results":r,"gain_over_sim_only_pp":r["sample_only"]["mape"]-r["fused"]["mape"]})
    print(json.dumps(r))
if __name__=="__main__":main()
