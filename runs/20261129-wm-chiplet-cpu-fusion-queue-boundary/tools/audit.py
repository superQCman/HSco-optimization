"""Recompute the quantitative claims from sealed cells, public evidence files and raw simulator ticks."""
from collections import Counter,defaultdict
from itertools import combinations
from statistics import mean
from math import isclose
import configparser
from ctx import *

def checked(condition,label):
    if not condition:raise ValueError(label)
def same(a,b):return isclose(a,b,rel_tol=1e-12,abs_tol=1e-9)
def label(x,y,tol=0.01):
    if abs(x-y)<=tol*max(x,y):return 0
    return 1 if x>y else -1
def main():
    s=read(OUT/"SCORES.json"); cost=read(OUT/"COSTS.json"); frozen=read(OUT/"FORECAST_SEAL.json")
    verify(read(R/"manifest.start.json")["pins"]); verify(frozen["pins"])
    es=events();ind=lambda k,kind:next(i for i,v in enumerate(es) if v["id"]==k and v["event"]==kind)
    assert ind("seal","finish")<ind("direct","start")<ind("direct","finish")<ind("noreuse","start")
    ns=[json.loads(x) for x in (RAW/"launches.jsonl").read_text().splitlines()]
    gs={v["q"] for v in ns if v["role"]=="cal"};assert not gs & set(LOCK["blind_sq"])
    assert all(not str(p).endswith("/139/reference.json") and "direct_sq" not in str(p) for p in frozen["pins"])
    cases=read(P2/"139/cases.json"); dev=read(P2/"106/cases.json"); src={c["family"]:c for c in dev}
    fromcsv=lambda name:list(csv.DictReader((OUT/name).open()))
    exported=fromcsv("POINTS.csv");cpairs=fromcsv("PAIRS.csv"); wp=fromcsv("PROJECTED_PAIRS.csv")
    assert len(exported)==220 and len(cpairs)==440 and len(wp)==10
    cfg=read(CONF/"ARCH.json"); flat={}; expected=s["groups"]["all"].keys()-{"n"}
    agg=defaultdict(lambda:defaultdict(float)); maps={}; checks=0;
    for q in LOCK["sq"]:
        folder=RAW/f"direct_sq{q}";ini=configparser.ConfigParser(strict=False);ini.read(folder/"config.ini")
        assert ini["system.cpu"]["sqentries"]==str(q) and ini["system.clk_domain"]["clock"]=="500"
        assert ini["system.cpu"]["needstso"]=="true" and ini["system.cpu"]["numrobentries"]=="112" and ini["system.cpu"]["lqentries"]=="35"
        for n,kib,ways in (("system.cpu.dcache",32,8),("system.l2",1024,16),("system.l3",4096,16)):
            assert (int(ini[n]["size"]),int(ini[n]["assoc"]))==(kib*1024,ways)
        meta=read(folder/"verified.json");ref=read(folder/"reference.json");assert meta["config_sha"]==sha(folder/"config.ini") and meta["labels"]==sha(folder/"reference.json")
        assert meta["output"]==read(RAW/"suite139/parity.json")["cpu_output"] and ref["period_ps"]==500 and ref["scope"]=="whole"
        assert [z["id"] for z in ref["rows"]]==[c["id"] for c in cases]
        effective={k:v for k,v in cfg.items() if k not in ("common","profiles")}
        effective["core"]={**cfg["common"],**cfg["profiles"][f"sq{q}"]}
        maps[str(q)]=hashlib.sha256(json.dumps(effective,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        for c,z in zip(cases,ref["rows"]):
            chron=z["end"]-z["begin"];assert chron%500==0 and chron//500==z["cycles"]
            cid=c["id"]; rawrow=frozen["predictions"][cid][str(q)];numbers={k:rawrow["fused" if k=="no_reuse" else k] for k in expected};numbers["gem5"]=chron//500
            flat[cid,q]=numbers
            for k,num in numbers.items():agg[q][k]+=num
            report=next(v for v in exported if v["case"]==cid and int(v["sq"])==q)
            assert all(same(float(report[k]),v) for k,v in numbers.items());checks+=1
    byfam=defaultdict(list)
    for c in cases:
        for f in c["files"]:assert sha(P2/"139"/f["name"])==f["sha256"]
        for q in LOCK["sq"]:
            row=frozen["predictions"][c["id"]][str(q)]
            byfam[c["family"]].append({"identical":row["fused"]==row["sim_family"],"distance":abs(row["fused"]-row["sim_family"]),
                "resource_residual":abs(row["target_resource"]-row["row_ratio"]*row["development_resource"])})
    def actual(comparison,k):
        a,b=int(comparison["q1"]),int(comparison["q2"]);cid=comparison["case"]
        u,v=(agg[a][k],agg[b][k]) if cid=="all_44" else (flat[cid,a][k],flat[cid,b][k])
        return u,v
    for sample,group in ((cpairs,"all"),(wp,"projected"),([z for z in cpairs if int(z["q1"]) in (8,16,48) and int(z["q2"]) in (8,16,48)],"blind")):
        for k in expected:
            right=0
            for z in sample:
                x,y=actual(z,k); ref_a,ref_b=actual(z,"gem5"); yes=label(ref_a,ref_b)
                assert int(z[k])==label(x,y) and int(z[k+"_exact"])==label(x,y,0.)
                assert int(z["gem5"])==yes and same(float(z["gem5_difference_pct"]),100*(ref_a-ref_b)/max(ref_a,ref_b))
                right+=label(x,y)==yes
            assert rcheck(s,group,k,right,len(sample))
    for k in expected:
        for group,pred in (("all",lambda c,q:True),("blind",lambda c,q:q in LOCK["blind_sq"]),("ln",lambda c,q:c["family"].startswith("ln")),("mul",lambda c,q:c["family"].startswith("mul"))):
            vals=[abs(flat[c["id"],q][k]/flat[c["id"],q]["gem5"]-1)*100 for c in cases for q in LOCK["sq"] if pred(c,q)]
            assert same(mean(vals),s["groups"][group][k]["mape"])
    # Rebuild type-specific simple predictor independently, without imports from prediction/scoring code.
    anchorfiles={q:read(RAW/f"cal_sq{q}/reference.json")["rows"] for q in gs}
    for c in cases:
        d=src[c["family"]];sc=c["rows"]/d["rows"];m={q:next(v["cycles"] for v in vs if v["id"]==d["id"]) for q,vs in anchorfiles.items() if any(v["id"]==d["id"] for v in vs)}
        for q in LOCK["sq"]:
            hi=min((j for j in m if j>=q),default=max(m));lo=max((j for j in m if j<=q),default=min(m))
            if c["family"].startswith("ln") and lo!=hi:
                w=(1/q-1/hi)/(1/lo-1/hi); est=(m[hi]+w*(m[lo]-m[hi]))*sc
            else:est=m[hi]*sc
            assert same(est,flat[c["id"],q]["sim_family"])
    old=RUNS/"20261129-wm-chiplet-cpu-fusion-efficiency";oc={c["id"]:c for c in read(old/"raw/P2/137/cases.json")}
    differences=sum(c["id"] not in oc or c["files"][0]["sha256"]!=oc[c["id"]]["files"][0]["sha256"] for c in cases)
    lineage=[];previous_case_count=0
    for q in LOCK["sq"]:
        ref=old/f"raw/P4/direct_sq{q}/reference.json"
        assert sha(ref)==read(old/f"raw/P4/direct_sq{q}/verified.json")["labels"]
        prior={v["id"]:v["cycles"] for v in read(ref)["rows"]}
        for c in cases:
            cid=c["id"]
            if cid not in prior or cid not in oc:continue
            earlier=oc[cid]
            if (c["family"],c["rows"],c["first_row"])!=(earlier["family"],earlier["rows"],earlier["first_row"]):continue
            now=int(flat[cid,q]["gem5"]);before=prior[cid];previous_case_count+=1
            lineage.append({"family":c["family"],"same_cycles":now==before,"abs_diff":abs(now-before)})
    lineage_summary={"matched_points":previous_case_count,"identical_target_cycles":sum(z["same_cycles"] for z in lineage),
        "maximum_absolute_cycle_difference":max((z["abs_diff"] for z in lineage),default=None),
        "by_family":{fam:{"matched":sum(z["family"]==fam for z in lineage),"identical_cycles":sum(z["family"]==fam and z["same_cycles"] for z in lineage)} for fam in byfam},
        "source_seed":137,"purpose":"Retrospective measurement of whether a new natural scenario changes the selected target CPU behavior. Source labels were not read by the new forecasting routine."}
    summ={f:{"n":len(v),"exact_match_with_type_rule":sum(w["identical"] for w in v),"max_delta_cycles":max(w["distance"] for w in v),
             "max_structural_target_minus_rowscaled_dev_cycles":max(w["resource_residual"] for w in v)} for f,v in byfam.items()}
    same_entry=sum(v["fused"]==v["no_entry"] for v in flat.values());assert same_entry==220
    equal_blind=sum(flat[c["id"],q]["fused"]==flat[c["id"],q]["sim_family"] for c in cases for q in LOCK["blind_sq"])
    equal_labels=sum(int(z["fused"])==int(z["sim_family"]) for z in cpairs)
    equal_projection=sum(int(z["fused"])==int(z["sim_family"]) for z in wp)
    assert (equal_blind,equal_labels,equal_projection)==(132,440,10)
    balanced={k:mean(s["groups"][fam][k]["mape"] for fam in byfam) for k in expected}
    # Rebuild cold ratio from the raw wall ledger and archived one-time jobs rather than from quoted route totals.
    def elapsed_for(where,k):
        with (where/"cost_ledger.csv").open() as f:x,=[v for v in csv.DictReader(f) if v["id"]==k]
        assert x["exit_code"]=="0";return float(x["wall_time_s"])
    common=sum(elapsed_for(R,k) for k in ("freeze","capture_new","build_common","build_test"))
    cold=common+sum(elapsed_for(R,k) for k in ("dev_lineage","build_dev","calibration","anchors","cold","build_memory","reuse","seal","entry_control"))
    jobs=cost["prior_shared_preparation_and_diagnostic_s"]+cost["prior_analytical_trace_and_entry_labels"]+cost["original_training_jobs"]
    cold+=sum(elapsed_for(RUNS/j["archive"],j["job"]) for j in jobs)
    ratio=(common+elapsed_for(R,"direct"))/cold;assert same(ratio,cost["speedup"])
    assert sum(x["exact_match_with_type_rule"] for x in summ.values())==218
    figs=cmd(["pdfinfo",OUT/"CPU_ABLATION_CN.pdf"],text=True,capture_output=True).stdout
    assert any(l.startswith("Pages:") and l.split()[-1]=="6" for l in figs.splitlines())
    result={"all_heldout_points_recomputed":checks,"rows_source_bytes_checked":sum(len(c["files"]) for c in cases),
         "all_heldout_pairs_per_method":440,"projected_pairs_per_method":10,"methods":sorted(expected),
         "type_rule_rebuilt_without_the_solver":220,"type_rule_equivalence":summ,"balanced_four_family_mape":balanced,
         "unchanged_main_points_with_entry_off":same_entry,"exactly_equal_unseen_simple_and_fused":equal_blind,"equal_decisions_simple_and_fused":equal_labels,"equal_total_decisions_simple_and_fused":equal_projection,
         "primary_target_data_sha_differs_from_old_seed137":differences,"retrospective_cycles_across_real_seeds":lineage_summary,"cold_wall_s_recomputed":cold,"speed_ratio_recomputed":ratio,
         "effective_cpu_config_sha256":maps,"six_page_pdf_checked":True,"shared_domain_note":"Repeated events within one true scenario are not independent scenario replications."}
    if "--check" in sys.argv:
        assert result==read(OUT/"AUDIT.json")
        print("Recomputed all 220 points, pairing outcomes, cold wall time and matched simple-rule predictions.")
    else:
        save(OUT/"AUDIT.json",result)
def rcheck(s,g,k,r,n):
    return s["rank"][g][k]["correct"]==r and s["rank"][g]["pairs"]==n
if __name__=="__main__":main()

