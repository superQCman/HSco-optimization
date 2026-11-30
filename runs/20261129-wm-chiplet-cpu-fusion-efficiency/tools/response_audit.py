"""Post-score capacity response diagnostic. No values are fed back into the forecast."""
from collections import defaultdict
from statistics import median
from ctx import *
def evaluate():
    sealed=read(OUT/"FORECAST_SEAL.json")["predictions"]
    with (OUT/"POINTS.csv").open() as stream:rows=list(csv.DictReader(stream))
    by=defaultdict(dict)
    for r in rows:by[(r["family"],r["case"])][int(r["sq"])]=r
    groups=defaultdict(list);items=[]
    for (family,cid),p in by.items():
        ref=lambda q:int(p[q]["gem5"])
        v4,v32=ref(4),ref(32)
        material=abs(v4-v32)>.01*max(v4,v32)
        for q in LOCK["blind_sq"]:
            structural=sealed[cid][str(q)]["shape_fraction"]
            actual=(ref(q)-v32)/(v4-v32) if material else None
            predicted=float(p[q]["fused"])
            row={"family":family,"case":cid,"q":q,"endpoints_material":material,"structural_fraction":structural,
                "actual_fraction":actual,"ape_pct":abs(predicted/ref(q)-1)*100,
                "start_4_ape_pct":100*abs(float(p[4]["fused"])/v4-1),
                "end_32_ape_pct":100*abs(float(p[32]["fused"])/v32-1)}
            groups[family,q].append(row);items.append(row)
    dest=OUT/"CAPACITY_RESPONSE.csv"
    with dest.open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(items[0]));w.writeheader();w.writerows(items)
    summary=[]
    for (family,q),vals in sorted(groups.items()):
        stable=[v for v in vals if v["endpoints_material"]]
        summary.append({"family":family,"q":q,"cases":len(vals),"material_endpoint_cases":len(stable),
            "typical_point_ape":median(v["ape_pct"] for v in vals),"median_q4_ape":median(v["start_4_ape_pct"] for v in vals),
            "median_q32_ape":median(v["end_32_ape_pct"] for v in vals),
            "median_structural_fraction":median(v["structural_fraction"] for v in stable) if stable else None,
            "median_actual_fraction":median(v["actual_fraction"] for v in stable) if stable else None})
    save(OUT/"CAPACITY_RESPONSE.json",{"groups":summary,"definition":"Relative position of q between measured 4 and 32 endpoints for each target. Skip near-tied endpoints. Uses independent target labels only after scoring, no model update."})
    return max(summary,key=lambda v:v["typical_point_ape"])
