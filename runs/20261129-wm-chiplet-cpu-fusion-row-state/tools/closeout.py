"""Read only finished intervals and bytes from the parked run. Never start a simulator."""
import configparser
import re
from collections import Counter
from itertools import combinations
from statistics import mean
from ctx import *
from history import history,elapsed
C=R/"closeout"
METHODS=("pure","fused","sim_family","sim_inverse","sim_linear","sim_upper","sim_nearest","two_anchor_fused","two_point_family","two_point_inverse","row_scaled","without_exact16","no_entry")
def direction(a,b):return 0 if abs(a-b)<=.01*max(a,b) else (1 if a>b else -1)
def get_data():
    verify(read(R/"manifest.start.json")["pins"]);seal=read(OUT/"FORECAST_SEAL.json");verify(seal["pins"])
    c=read(P2/"151/cases.json");oracle=read(RAW/"suite151/parity.json");pred=seal["predictions"]
    assert sha(RAW/"suite151/cpu_output.bin")==oracle["cpu_output"];cases={x["id"]:x for x in c};rows=[];coverage={}
    for q in LOCK["sq"]:
        path=RAW/f"direct_sq{q}"
        if not path.exists():
            coverage[q]={"state":"not_started","verified":None};continue
        ini=configparser.ConfigParser(strict=False);ini.read(path/"config.ini")
        assert int(ini["system.cpu"]["sqentries"])==q and ini["system.clk_domain"]["clock"]=="500"
        complete=(path/"verified.json").is_file()
        if complete:
            vr=read(path/"verified.json");rf=read(path/"reference.json")
            assert vr["output"]==oracle["cpu_output"] and vr["labels"]==sha(path/"reference.json") and rf["sq"]==q and rf["period_ps"]==500
            recorded=[(z["id"],z["begin"],z["end"],z["cycles"]) for z in rf["rows"]]
        else:
            log=(path/"gem5.log").read_text();lines=log.splitlines();recorded=[]
            tick=re.compile(r"Entering event queue @ (\d+)\.")
            with (path/"output.bin").open("rb") as source:
                for j,line in enumerate(lines):
                    if not line.startswith("ROI "):continue
                    _,key,cid,sz=line.split();assert int(key)==q
                    before=tick.search(lines[j-1]);after=tick.search(lines[j+1]) if j+1<len(lines) else None
                    if after is None:break
                    assert before
                    ref=oracle["segment_hashes"][len(recorded)];b=source.read(ref["bytes"])
                    if len(b)<ref["bytes"]:break
                    assert cid==ref["id"] and hashlib.sha256(b).hexdigest()==ref["output_sha256"]
                    recorded.append((cid,int(before[1]),int(after[1]),int(sz)))
        for i,(cid,lo,hi,cycles) in enumerate(recorded):
            assert c[i]["id"]==cid and hi-lo==500*cycles and cycles>0
            v=pred[cid][str(q)];rows.append({"case":cid,"step":c[i]["step"],"family":c[i]["family"],"rows":c[i]["rows"],"sq":q,"complete_capacity":complete,"begin_ps":lo,"end_ps":hi,"gem5":cycles,**{m:v[m] for m in METHODS}})
        assert len(recorded)==66 if complete else 0<len(recorded)<=66
        coverage[q]={"state":"complete" if complete else "parked","verified":len(recorded),"last_id":recorded[-1][0]}
    by={(v["case"],v["sq"]):v for v in rows};pairs=[]
    for cid in cases:
        for a,b in combinations([q for q in LOCK["sq"] if (cid,q) in by],2):
            p,q=by[cid,a],by[cid,b]
            pairs.append({"case":cid,"family":cases[cid]["family"],"q1":a,"q2":b,**{m:direction(p[m],q[m]) for m in ("gem5",*METHODS)},"observed_pct":100*(p["gem5"]-q["gem5"])/max(p["gem5"],q["gem5"]),"forecast_pct":100*(p["fused"]-q["fused"])/max(p["fused"],q["fused"])})
    return rows,pairs,coverage
def summarize(rows,pairs,cov):
    g={}
    def metrics(ds):
        return {"n":len(ds),**{m:mean(100*abs(v[m]/v["gem5"]-1) for v in ds) for m in METHODS}}
    def rank(ds):
        return {"n":len(ds),"real_ties":sum(v["gem5"]==0 for v in ds),**{m:sum(v["gem5"]==v[m] for v in ds) for m in METHODS}}
    g["all_observed"]=metrics(rows);g["unseen_observed"]=metrics([v for v in rows if v["sq"] in LOCK["blind_sq"]])
    for q,x in cov.items():
        if x["verified"]:g[str(q)]=metrics([v for v in rows if v["sq"]==q])
    specific=[v for v in pairs if (v["q1"],v["q2"],v["family"])==(16,24,"ln_mid")]
    rankgroups={f"{a}/{b}":rank([v for v in pairs if (v["q1"],v["q2"])==(a,b)]) for a,b in sorted({(v["q1"],v["q2"]) for v in pairs})}
    for q,rec in cov.items():
        if rec["state"]!="complete":continue
        cohort=[v for v in rows if v["sq"]==q]
        assert len(cohort)==66
    fullqs=[q for q,d in cov.items() if d["state"]=="complete"]
    window=[]
    for a,b in combinations(fullqs,2):
        sums=lambda q,k:sum(v[k] for v in rows if v["sq"]==q)
        window.append({"q1":a,"q2":b,**{m:direction(sums(a,m),sums(b,m)) for m in ("gem5",*METHODS)}})
    hist=history();old=RUNS/"20261129-wm-chiplet-cpu-fusion-efficiency"
    shared_hist=sum(elapsed(k,j) for k,j in [(P3,"capture_paired_01"),(P3,"qualify_raw_capture"),(old,"entry_diagnostic"),(OLD,"diagnose_entry")])
    standard={k:elapsed(R,k) for k in ("freeze","capture_new","build_common","build_test","capture_dev","build_dev","factorial_guests","factorial_cal","calibration")}
    cold={k:elapsed(R,k) for k in ("cold_rebuild","build_layout","reuse","entry_control","seal")}
    structural_hist=sum(x["actual_wall_s"] for x in hist)+sum(elapsed(OLD,k) for k in ("capture_106","job_cal_cal_mul_sq4","job_cal_cal_mul_sq32"))
    ev=[json.loads(l) for l in (RAW/"launches.jsonl").read_text().splitlines()]
    pause=read(R/"environment/PAUSE_RECEIPT.json")
    elapsed_active=(pause["monotonic_ns"]-min(x["start_ns"] for x in ev if x["role"]=="direct"))/1e9
    stats_path=lambda q:RAW/f"factorial/n24/sq{q}/stats.txt"
    selected=("simInsts","system.cpu.commitStats0.numLoadInsts","system.cpu.commitStats0.numStoreInsts","system.cpu.iew.lsqFullEvents")
    stat={str(q):{t[0]:int(t[1]) for l in stats_path(q).read_text().splitlines() if len(t:=l.split())>1 and t[0] in selected} for q in (23,25)}
    ref=read(OUT/"ROW_LABELS.json")["cycles"]["24"];w=(1/24-1/25)/(1/23-1/25);mid=ref["23"]*w+ref["25"]*(1-w)
    return {"run":R.name,"status":"paused_at_user_request","holdout_seed":151,"development_seed":149,"sealed_forecast_hash":sha(OUT/"FORECAST_SEAL.json"),"coverage":cov,"verified_points":len(rows),"registered_points":396,"verified_pairs":len(pairs),"registered_pairs":990,"mape_percent":g,"rank_observed":rank(pairs),"rank_by_pair":rankgroups,"whole_projected_pairs_observed":window,"budget_total_sum_pairs":15,
        "all_capacity_accuracy_pass":None,"all_rank_gate":"fail_counterexample_observed" if any(v["fused"]!=v["gem5"] for v in pairs) else "pending","qualified_tenfold":None,"six_capacity_wall_s":None,
        "mid24_pair":{"available":len(specific),"wrong":sum(v["gem5"]!=v["fused"] for v in specific),"ref_pct_range":[min(v["observed_pct"] for v in specific),max(v["observed_pct"] for v in specific)],"fused_pct":specific[0]["forecast_pct"],"neighbor_development_cycles_23_25":[ref["23"],ref["25"]],"interpolated_q24":mid,"whole_guest_development_counters":stat},
        "cost":{"common_and_dev_s":standard,"additional_structural_stages_s":cold,"prior_shared_s":shared_hist,"prior_structural_s":structural_hist,"fusion_including_trace_and_cal_s":sum(standard.values())+shared_hist+sum(cold.values())+structural_hist,"simple_equal_calibration_s":sum(standard.values())+shared_hist+elapsed(R,"baselines")+elapsed(R,"seal"),"active_direct_until_SIGSTOP_s":elapsed_active,"active_direct_and_common_to_pause_s":elapsed_active+sum(standard[k] for k in ("freeze","capture_new","build_common","build_test")),"complete_direct_batch_s":None,"matched_speedup":None},
        "budget_actual":{"gpu_captures":2,"dev_stream_starts":sum(x["role"]=="cal" for x in ev),"dev_row_starts":len((RAW/"row_launches.jsonl").read_text().splitlines()),"direct_starts":sum(x["role"]=="direct" for x in ev),"entry_starts":0,"structural_sweeps":1,"zero_tick_decodes":2,"guest_builds_or_specializations":8,"model_builds":3,"rtl_starts":0},"sealed_contrasts":read(OUT/"SEALED_CONTRASTS.json")["method_vs_fused"]["sim_family"]}
def export(p,rows):
    with p.open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def main(check=False):
    rows,pairs,cov=get_data();s=summarize(rows,pairs,cov)
    if check:
        assert json.loads(json.dumps(s))==read(C/"STATUS.json")
        for p,v in [(C/"POINTS.csv",rows),(C/"PAIRS.csv",pairs)]:
            with p.open() as f:assert list(csv.DictReader(f))==[{k:str(z) for k,z in r.items()} for r in v]
    else:
        C.mkdir();save(C/"STATUS.json",s);export(C/"POINTS.csv",rows);export(C/"PAIRS.csv",pairs)
    print(len(rows),len(pairs),cov,s["mape_percent"]["all_observed"]["fused"],s["rank_observed"]["fused"],s["mid24_pair"])
if __name__=="__main__":main("--check" in sys.argv)

