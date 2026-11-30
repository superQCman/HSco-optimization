"""Read-only verification of the completed run, using only the Python standard library."""
import csv,gzip,hashlib,json,math
from pathlib import Path
from statistics import mean
run=Path(__file__).resolve().parents[1]
def get(path):return json.loads(path.read_bytes())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
manifest=get(run/"manifest.json");seal=get(run/"derived/prediction_seal.json");workspace=run.parents[1]
for name,entry in manifest["artifacts"].items():
    p=run/name
    assert p.stat().st_size==entry["bytes"] and sha(p)==entry["sha256"],name
assert all(sha(workspace/name)==v for name,v in seal["sha256"].items())
rows=list(csv.DictReader((run/"derived/all_point_errors.csv").open()))
results=get(run/"derived/scores.json");split=get(run/"configs/BUDGET_LOCK.json")["holdout"]["buckets"]
selected=[r for r in rows if r["role"]=="holdout"];assert len(selected)==16
for group,programs in split.items():
    errs=[]
    for r in selected:
        if r["program"] not in programs:continue
        predicted=(float(r["B"])+int(r["R"])-int(r["H"]))/int(r["model_body_macros"])
        ref=int(r["gem5_cycles"])/int(r["gem5_retired"])
        errs.append(100*abs(predicted/ref-1))
    assert len(errs)==8
    deviation=mean(errs)
    assert math.isclose(deviation,results["summary"][group]["MAPE_pct"]["primary"],abs_tol=1e-10)
    print(group,len(errs),f"{deviation:.6f}%", "pass" if deviation<=5 else "fail")
print("Verified",len(manifest["artifacts"]),"retained files and",len(seal["sha256"]),"sealed identities.")

