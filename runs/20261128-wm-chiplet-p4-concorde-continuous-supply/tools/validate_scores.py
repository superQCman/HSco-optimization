"""Reconstruct scores from raw reference counters and matching clocks; compare historical interventions separately."""
from continuous_inputs import *
from measure_new import seal_check
from statistics import mean,median
from math import isclose
from prefetch_context import marker,stats_block
from collections import defaultdict
import csv
def table(name,rows):
    with (OUT/name).open("x",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
def summarize(rows):
    return {"points":len(rows),"MAPE_pct":{m:mean(r[m+"_APE"] for r in rows) for m in ("primary","previous","standalone","backend")},
            "mean_signed_primary_pct":mean(r["signed_pct"] for r in rows),"worst_primary_pct":max(r["primary_APE"] for r in rows),
            "under_5_individually":sum(r["primary_APE"]<=5 for r in rows)}
def score():
    order=seal_check();assert order[1] is not None
    sel=read(OUT/"prediction_seal.json");cases=read(CONF/"CASES.json")
    test=read(OUT/"o3_references.json");pred=read(OUT/"predictions.json");sc=read(OUT/("schedules_"+sel["version"]+".json.gz"))
    meta=read(OUT/"serial_input_parity.json");old_o3={p:read(p/"derived/o3_references.json") for p in (BASE,BLIND,S)}
    controls=read(previous.CONTROLS/"derived/qualified_cells.json");wctrl=read(T/"derived/causal_cases.json")
    oldrefs={};rowtab={};validated_files=0;checked=0
    for q in cases:
        n=q["program"];p=q["profile"];k=q["key"];pr=pred[k];r=sc[k]
        if q["role"]=="holdout":
            v=test[k];loc=RAW/v["job"];filelist=read(loc/"files.json")
            assert digest(loc/"files.json")==v["raw_index_sha256"];cfg=config_dict(gzip.decompress((loc/"config.ini.gz").read_bytes()).decode())
            m=marker(loc.with_suffix(".log"));clock=int(cfg[cfg["system.cpu"]["clk_domain"]]["clock"])
            dt=m["roi_end_tick"]-m["roi_begin_tick"];stats=stats_block(gzip.decompress((loc/"stats.txt.gz").read_bytes()).decode(),dt)
            cycles=int(stats["system.cpu.numCycles"]);ni=int(stats["simInsts"]);assert dt==cycles*clock
            assert ni==pr["reference_retirement_expected"] and m["checksum_hex"]==oracle(n) and digest(elf(n))==v["elf_sha256"]
            assert pr["arch_sha256"]==v["architecture_sha256"] and (ni,cycles)==(v["retired"],v["cycles"]) and v["pc_and_stores_matched"]==ni-3
            checked+=v["pc_and_stores_matched"];validated_files+=1;refpath=str(loc.relative_to(ROOT))
        elif q["table"] or q["div"]!=20 or (q["code"] and n in ("embench_ud_lu","embench_aes128")):
            ident=f"{n}_{p}_div{q['div']}_code{int(q['code'])}_table{int(q['table'])}";v=wctrl[ident];cycles=v["cycles"];ni=v["retired"];refpath=str((T/"raw/P4"/("sim_"+ident)).relative_to(ROOT))
        elif q["code"]:
            ident=n+"_tage_text_primed_d1";v=controls[ident];cycles=v["cycles"];ni=v["retired"];refpath=str((previous.CONTROLS/"raw/P4"/("sim_"+ident)).relative_to(ROOT))
        else:
            owner=previous.parent(n);v=old_o3[owner][k];cycles=v["cycles"];ni=v["retired"];refpath=str((owner/"raw/P4"/v["job"]).relative_to(ROOT))
        assert (ROOT/refpath).exists() and ni==pr["body_macros"]+3
        N=pr["body_macros"];actual=cycles/ni
        independent=(pr["B"]+(r["0"]["exit_execute"]-r["0"]["entry_execute"])-(r["1"]["exit_execute"]-r["1"]["entry_execute"]))/N
        assert isclose(independent,pr["methods"]["primary"],abs_tol=1e-11) and isclose(pr["primary_cycles"],pr["B"]+pr["exposed"],abs_tol=1e-8)
        row={"key":k,"role":q["role"],"program":n,"profile":p,"gem5_cycles":cycles,"gem5_retired":ni,"model_body_macros":N,
            "gem5_CPI":actual,"B":pr["B"],"R":pr["R"],"H":pr["H"],"phi":pr["exposed"],"primary_cycles":pr["primary_cycles"],
            "raw_reference":refpath,"reset_CPI":pr["methods"].get("reset"),"reset_APE":None,"same_denominator_cycles_APE":100*abs(pr["primary_cycles"]/cycles-1)}
        for method in ("primary","previous","standalone","backend"):
            est=pr["methods"][method];row[method+"_CPI"]=est;row[method+"_APE"]=100*abs(est/actual-1)
        row["signed_pct"]=100*(independent/actual-1)
        if row["reset_CPI"] is not None:row["reset_APE"]=100*abs(row["reset_CPI"]/actual-1)
        rowtab[k]=row
    hold=[rowtab[k] for k in test];dev=[v for v in rowtab.values() if v["role"]=="development"]
    groups={"all_new":hold,"historical_development":dev,"natural_development":[r for r in dev if r["key"].count("/")==1]}
    groups.update({g:[v for v in hold if v["program"] in progs] for g,progs in PLAN["holdout"]["buckets"].items()})
    groups.update({n:[v for v in rowtab.values() if v["program"]==n and v["key"].count("/")==1] for n in DEV+HOLD})
    summary={k:summarize(rs) for k,rs in groups.items()};gate={k:summary[k]["MAPE_pct"]["primary"]<=5 for k in PLAN["holdout"]["buckets"]}
    pair=[]
    for n in HOLD:
        for axis,ls in [("LQ",[(f"{c}_q15",f"{c}_q35") for c in ("larger","smaller")]),
                        ("cache",[(f"smaller_q{q}",f"larger_q{q}") for q in (15,35)])]:
            for a,b in ls:
                x,y=[rowtab[n+"/"+p] for p in (a,b)];observed=100*(1-y["gem5_CPI"]/x["gem5_CPI"])
                model=100*(1-y["primary_CPI"]/x["primary_CPI"])
                pair.append({"program":n,"axis":axis,"from_profile":a,"to_profile":b,"from_gem5_cycles":x["gem5_cycles"],"to_gem5_cycles":y["gem5_cycles"],
                 "gem5_gain_pct":observed,"model_gain_pct":model,"absolute_gap_pp":abs(observed-model),"eligible_ge_1pct":abs(observed)>=1,"same_direction":model*observed>0})
    def change(f,a,b):
        x,y=rowtab[a],rowtab[b];return {"factor":f,"from_key":a,"to_key":b,"gem5_cycles_removed":x["gem5_cycles"]-y["gem5_cycles"],
           **{m+"_cycles_removed":(x[m+"_CPI"]-y[m+"_CPI"])*x["model_body_macros"] for m in ("primary","previous","standalone","backend","reset")}}
    pairs=[]
    for v in csv.DictReader((T/"derived/paired_effects.csv").open()):
        def key(ident):
            c=wctrl[ident]["cell"];return condition(c["program"],c["profile"],c["code"],c["table"],c["div"])["key"]
        item=change(v["factor"],key(v["first"]),key(v["second"]));assert item["gem5_cycles_removed"]==int(v["gem5_cycles_saved"]);pairs.append(item)
    for n in ("wiki_insertion","nettle_sha256_compress"):pairs.append(change("code warm",n+"/larger_q11",condition(n,"larger_q11",True)["key"]))
    tags={}
    for n in ("embench_ud_lu","embench_aes128"):
        p="larger_q13";k=n+"/"+p;ident=n+"_"+p+"_div20_code0_table0"
        ref=read(T/"raw/P4"/("sim_"+ident)/"residency.json.gz")["roi_begin"]["code"]
        truth={v for v,_,_,mask,_ in ref if mask&1};mapping=meta[n]["code_line_physical"]
        entry={variant:{int(v) for v,l in mapping.items() if l in sc[k][mode]["entry_code_lines"]} for variant,mode in (("continuous","0"),("reset","2"))}
        tags[n]={"same_addresses_as_gem5":entry["continuous"]==truth,"truth":sorted(map(hex,truth)),**{v:sorted(map(hex,lines)) for v,lines in entry.items()}}
    table("all_point_errors.csv",list(rowtab.values()));table("hardware_pairs.csv",pair);table("controlled_changes.csv",pairs)
    x,y=[rowtab["hpcg_v6_local/larger_q"+str(q)] for q in (15,35)]
    dq={"gem5_cycles_saved":x["gem5_cycles"]-y["gem5_cycles"],"B_cycles_saved":x["B"]-y["B"],"exposed_cycles_saved":x["phi"]-y["phi"],"whole_R_cycles_saved":x["R"]-y["R"],
        "primary_cycles_saved":x["primary_cycles"]-y["primary_cycles"],"O3_Q15_rename_LQ_full_events":test[x["key"]]["diagnostic_only"]["system.cpu.rename.LQFullEvents"]}
    # A separately comparable cycle score removes the three timing-marker epilogue macro instructions from the denominator convention.
    common={k:mean(r["same_denominator_cycles_APE"] for r in rs) for k,rs in groups.items() if k in PLAN["holdout"]["buckets"] or k=="all_new"}
    write(OUT/"scores.json",{"summary":summary,"separate_5pct_gates":gate,"joint_pass":all(gate.values()),"reference_clocks_recomputed":validated_files,
         "holdout_seal_finish_then_first_O3_indices":order,"body_pc_store_matches":checked,"eligible_hardware_pairs":sum(r["eligible_ge_1pct"] for r in pair),
         "direction_correct_eligible":sum(r["eligible_ge_1pct"] and r["same_direction"] for r in pair),
         "local_hpcg_queue_decomposition":dq,"same_denominator_MAPE_pct":common,"development_entry_line_identity":tags,
         "formula":"Mean per-point absolute [(B+R-H)/body_macros / (gem5_cycles/gem5_retired) - 1] * 100. Finite signed numerator, no clipping. Countercheck separately compares target cycles with identical denominator.",
         "scope":"One pinned host, public x86 gem5 O3 only; two new distinct programs and two inputs of one sparse kernel with four hardware settings each; prior 51 controls/development are descriptive."})
    print({g:summary[g] for g in ("all_new",*gate)},dq,tags,flush=True)
if __name__=="__main__":score()

