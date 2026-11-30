"""Compare the analytical evaluator and a matched component-level reference."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing

from clocked_reference import *
from score_ddr import percent

def input_bundle():
    paths=[CONF/"STORAGE_REFERENCE_LOCK.json",OUT/"WINDOW_NEUTRAL_WORK.json",
           OUT/"CPU_COMMON_PROXY.json",OUT/"BASELINE_STORAGE_STRATA.json",
           OUT/"DDR_SERVICE_ERRORS.csv",OUT/"DDR_SERVICE_ADMISSION.json",
           NPU/"derived/RTL_SERVICE_ERRORS.csv", NPU/"derived/SERVICE_ADMISSION.json",
           WORK/"libddr_reference.so",WORK/"ramulator2-src/libramulator.so",
           RUN/"tools/clocked_reference.py",RUN/"tools/ddr_reference.cpp",RUN/"tools/score_ddr.py",Path(__file__).resolve()]
    for label in "AB":
        paths.extend((P3/f"configs/effective_{label}.json",
                      NPU/f"derived/replay_{label}/evaluation_result.json"))
    return paths

def seal():
    cases=read(CONF/"STORAGE_REFERENCE_LOCK.json")
    verify_pins(cases["input_sha256"])
    whole=[(mapper,mode,label) for mapper in cases["mappers"]
           for mode in ("analytical","reference") for label in "AB"]
    assert len(whole)==read(CONF/"ROUND_GATE.json")["queue_budgets"]["storage_and_reference"]["cap_full_window_evaluations"]
    write(CONF/"WINDOW_REFERENCE_SEAL.json",{
        "input_sha256":pins(input_bundle()),"traversal":whole,
        "hardware":"One FIFO each for shared DMA, D2D and DRAM descriptors. Private array/configuration port per tile. Admission with SRAM lifetime carried from validated mapping. Operator boundaries reset local clock phase for both clocked paths.",
        "external_memory":"Two stock DDR4-2933W address mappers, identical within each A/B comparison. Mixed row state sampled in selected full ops, all full-window reference recipe evaluations use isolated request costs.",
        "reference":"RTL local array and DMA cycle data, stock memory completion, independent FIFO and edge schedule. Full graph summaries use grouping of deterministically identical, serially admitted recipes.",
        "candidate":"Previously qualified nominal local analytical mechanisms. Replace DDR service only in address-policy/direction pairs that passed the frozen 5% isolated heldout gate. D2D service is analytical context in both paths.",
        "error_metric":"Candidate-minus-reference divided by reference. Report NPU-only window errors, Step and representative operation/span errors. Absolute full-window is symbolic C + NPU; optional legacy common CPU proxy never scores as a reference.",
        "full_target_gate":"Cross-check mapping rank in both tested DDR layouts. Full target silicon and absolute CPU timing remain independent evidence gaps.",
        "no_online_policy":True})

def hardware(label):
    m=read(P3/f"configs/effective_{label}.json")
    assert m["legality"]=="valid"
    hw=m["effective"]["hardware"]
    assert hw["npu_tiles_per_chiplet"]==2 and hw["dma_engines"]==hw["d2d_links"]==hw["dram_controllers"]==1
    return m,hw

def ns(ticks):
    return ticks*1e9/HZ

def mode_table(choices, cases):
    tables=defaultdict(dict)
    with (OUT/"DDR_SERVICE_ERRORS.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            k=(int(row["tile"]),row["direction"],int(row["length_B"]))
            assert k not in tables[row["mapper"]]
            tables[row["mapper"]][k]=int(row["service_cycles"])
    assert set(tables)==set(cases["mappers"])==set(choices)
    return tables

def verify_capacity(blocks, hw):
    assert all(b["read_B"]+b["write_B"]<=hw["npu_sram_bytes_per_tile"] for b in blocks)
    assert all(b["tile"] in (0,1) for b in blocks)

def run_recipes(classes, service):
    output={}
    for name,blocks in classes.items():
        verify_capacity(blocks,service.hw)
        output[name]=simulate(blocks,service)[:2]
    return output

def consolidate(track, clocked, cpu):
    use=Counter(x["recipe"] for x in track["sequence"])
    npu=[0]*len(cpu)
    for row in track["sequence"]:
        step=row["step"]
        npu[step]+=clocked[row["recipe"]][0]
    use_stats=defaultdict(Counter)
    for recipe,n in use.items():
        for stage,values in clocked[recipe][1].items():
            use_stats[stage].update({k:n*v for k,v in values.items()})
    assert npu and all(t>0 for t in npu)
    assert sum(npu)==sum(n*clocked[recipe][0] for recipe,n in use.items())
    return {"npu_by_step_ticks":npu, "npu_total_ticks":sum(npu), "proxy_total_ticks":sum(npu)+sum(cpu),
            "weighted_stage_stats":{k:dict(v) for k,v in use_stats.items()}}

def make_local_rows(stratum, reference, baseline, ref_span, old_span, clock_multiplier, mapper,
                    model_span, cold_span):
    event_rows=[]
    for (block,stage),event in sorted(reference.items()):
        old=baseline["events"][block]
        start_old=old["old_start_ticks"][stage]*clock_multiplier
        finish_old=old["old_finish_ticks"][stage]*clock_multiplier
        ready_old=old["actual_ready_ticks"][stage]*clock_multiplier
        op_data={k:stratum[k] for k in ("hardware","step","op","branch","recipe")}
        event_rows.append({"mapper":mapper,**op_data,"block":block,"stage":STAGES[stage],
            "original_event_id":old["ids"][stage],"baseline_service_ns":ns(finish_old-start_old),
            "baseline_fifo_ns":ns(start_old-ready_old),"direct_service_ns":ns(event["finish"]-event["start"]),
            "direct_fifo_ns":ns(event["fifo_wait_ticks"]),"direct_edge_wait_ns":ns(event["edge_wait_ticks"]),
            "direct_DRAM_controller_admission_retries":event.get("controller_backpressure"),
            "direct_DRAM_first_accept_cycle":event.get("first_accept_cycle"),
            "direct_DRAM_last_accept_cycle":event.get("last_accept_cycle"),
            "direct_DRAM_last_response_cycle":event.get("last_response_cycle"),
            "direct_DRAM_completed_lines":event.get("lines"),"direct_DRAM_ACT":event.get("ACT"),
            "direct_DRAM_PRE":event.get("PRE")})
    group={"mapper":mapper,**stratum,"baseline_span_ns":ns(old_span), "analytic_span_ns":ns(model_span),
           "direct_span_ns":ns(ref_span),"isolated_ddr_composed_span_ns":ns(cold_span),
           "baseline_signed_pct":percent(old_span,ref_span),"analytic_signed_pct":percent(model_span,ref_span),
           "isolated_composed_signed_pct":percent(cold_span,ref_span)}
    for name,pool in (("dram",("dram_read","dram_write")),("dma",("dma_read","dma_write")),("d2d",("d2d_in","d2d_out"))):
        rows=[e for e in event_rows if e["stage"] in pool]
        for prefix,value in (("baseline_service","baseline_service_ns"),("direct_service","direct_service_ns"),
                             ("baseline_fifo","baseline_fifo_ns"),("direct_fifo","direct_fifo_ns")):
            group[f"{name}_{prefix}_sum_ns"]=sum(e[value] for e in rows)
    return group,event_rows

def run():
    experiment=read(CONF/"WINDOW_REFERENCE_SEAL.json")
    verify_pins(experiment["input_sha256"])
    lock=read(CONF/"STORAGE_REFERENCE_LOCK.json")
    neutral=read(OUT/"WINDOW_NEUTRAL_WORK.json")
    track=neutral["tracks"]
    assert neutral["timing_fields_imported"] is False and digest(LOGIC)==neutral["trace_sha256"]
    assert [s["step"] for s in neutral["step_branch"]]==list(range(32))
    branch={p["step"]:p["path"] for p in neutral["step_branch"]}
    cpu_data=read(OUT/"CPU_COMMON_PROXY.json")
    old_hz=cpu_data["common_source_tick_hz"]
    assert HZ%old_hz==0
    scale=HZ//old_hz
    cpu=[v*scale for v in cpu_data["shared_cpu_proxy_ticks_old"]]
    old=read(OUT/"BASELINE_STORAGE_STRATA.json")
    rtl=local_rtl_cycles()
    policy_scores=read(OUT/"DDR_SERVICE_ADMISSION.json")["map_direction_scores"]
    ddr=mode_table(policy_scores,lock)
    modes={}
    rows_by_step=[]
    direct_sums=[]
    events=[]
    crossings={}
    hashes={}
    baseline={}
    for label in track:
        mapping,hw=hardware(label)
        old_result=read(NPU/f"derived/replay_{label}/evaluation_result.json")
        assert mapping["effective_config_hash"]==old_result["effective_config_hash"]
        hashes[label]={"effective_config_hash":mapping["effective_config_hash"],"hardware_hash":mapping["hardware_hash"]}
        old_path=old_result["conditional_event_replay"]
        assert old_path["tick_hz"]==old_hz and len(old_path["step_action_completion_ticks"])==32
        old_edges=[0]+[old_path["step_action_completion_ticks"][str(i)]*scale for i in range(32)]
        assert old_edges[-1]==old_path["makespan_ticks"]*scale
        assert old_result["provenance"]["unsupported_local_service_keys"]=={}
        baseline[label]={"proxy_total_s":old_edges[-1]/HZ,"npu_s":(old_edges[-1]-sum(cpu))/HZ,
                         "step_proxy_ticks":[y-x for x,y in zip(old_edges,old_edges[1:])]}
        assert set(track[label]["classes"])=={r["recipe"] for r in track[label]["sequence"]}
        assert all(row["branch"]==branch[row["step"]] for row in track[label]["sequence"])

    live_lines=0
    for mapper in lock["mappers"]:
        selected={d:p["heldout_length"]["reference_admits_structural_service"] for d,p in policy_scores[mapper].items()}
        modes[mapper]={}
        crossings[mapper]={}
        direct={}
        for label in track:
            mapping,hw=hardware(label)
            classes=track[label]["classes"]
            analytic=Service(hw,"analytical",mapper,lock,rtl,ddr[mapper],selected)
            reference=Service(hw,"reference",mapper,lock,rtl,ddr[mapper],selected)
            qualified={name:run_recipes(classes,service) for name,service in (("analytical",analytic),("reference",reference))}
            a,r=(consolidate(track[label],qualified[m],cpu) for m in ("analytical","reference"))
            modes[mapper][label]={"analytical":a,"reference":r,"admitted_DDR":selected,
                "analytic_npu_signed_pct":percent(a["npu_total_ticks"],r["npu_total_ticks"]),
                "baseline_npu_signed_pct":percent(baseline[label]["npu_s"],r["npu_total_ticks"]/HZ),
                "sram_KiB_per_tile":hw["npu_sram_bytes_per_tile"]//1024,
                "work":track[label]["total"],"mapping":hashes[label]}
            for i,(p,q) in enumerate(zip(a["npu_by_step_ticks"],r["npu_by_step_ticks"])):
                rows_by_step.append({"mapper":mapper,"hardware":label,"step":i,"branch":branch[i],
                    "shared_cpu_legacy_proxy_ms":cpu[i]*1000/HZ,
                    "baseline_combined_proxy_ms":baseline[label]["step_proxy_ticks"][i]*1000/HZ,
                    "analytical_npu_ms":p*1000/HZ,"reference_npu_ms":q*1000/HZ,
                    "signed_npu_pct":percent(p,q),"analytical_combined_proxy_ms":(p+cpu[i])*1000/HZ,
                    "reference_combined_proxy_ms":(q+cpu[i])*1000/HZ})
            for stratum in lock["diagnostic"]:
                if stratum["hardware"]!=label:
                    continue
                recipe=stratum["recipe"]
                blocks=classes[recipe]
                if recipe not in direct:
                    memory=LiveMemory(mapper,lock["tile_regions_stride_B"])
                    with closing(memory):
                        warm=Service(hw,"reference",mapper,lock,rtl,ddr[mapper],selected,live=memory)
                        span,stats,records=simulate(blocks,warm)
                    line_count=sum(e["lines"] for e in records.values() if "lines" in e)
                    assert line_count==lock["direct_ops"][recipe]
                    live_lines+=line_count
                    direct[recipe]=span,records
                    print("DIRECT",mapper,recipe,len(blocks),line_count,"span_ns",ns(span),flush=True)
                span,records=direct[recipe]
                annotated=old[label][str(stratum["op"])]
                d,row=make_local_rows(stratum,records,annotated,span,annotated["old_npu_span_ticks"]*scale,
                    scale,mapper,qualified["analytical"][recipe][0],qualified["reference"][recipe][0])
                direct_sums.append(d)
                events.extend(row)
        a,b=(modes[mapper][label] for label in "AB")
        for mode in ("reference","analytical"):
            x,y=a[mode],b[mode]
            gap=x["npu_total_ticks"]-y["npu_total_ticks"]
            crossings[mapper][mode]={"A_minus_B_ms":gap*1000/HZ,"A_rank_lower":gap<0,"B_rank_lower":gap>0,
                "B_lower_npu_pct":gap*100/x["npu_total_ticks"],
                "B_lower_combined_legacy_CPU_proxy_pct":gap*100/x["proxy_total_ticks"]}
        crossings[mapper]["ranking_agrees"]=all(v["B_rank_lower"] for v in crossings[mapper].values())
        crossings[mapper]["analytical_gap_signed_pct"]=percent(
            crossings[mapper]["analytical"]["A_minus_B_ms"],crossings[mapper]["reference"]["A_minus_B_ms"])
        crossings[mapper]["old_gap_signed_pct"]=percent(
            (baseline["A"]["npu_s"]-baseline["B"]["npu_s"])*1000,crossings[mapper]["reference"]["A_minus_B_ms"])
        print("WINDOW",mapper,crossings[mapper],flush=True)

    used=live_lines+len(lock["mappers"])*lock["isolated_and_pair_lines_per_mapper"]
    assert used==lock["all_planned_reference_lines"]
    write_csv(OUT/"STORAGE_SELECTED_OPS.csv",direct_sums)
    write_csv(OUT/"STORAGE_SELECTED_EVENTS.csv",events)
    write_csv(OUT/"WINDOW_LATENCY_BY_ACTION.csv",rows_by_step)
    write(OUT/"JOINT_WINDOW_COMPARISON.json",{"status":"independent_scoped_ordering_versus_component_reference",
       "target_absolute_status":"uncalibrated","timebase_tick_Hz":HZ,
       "full_target_symbolic":"T_A=C+NPU_A, T_B=C+NPU_B; equal C cancels only under the frozen serialized policy.",
       "legacy_CPU_proxy_s":sum(cpu)/HZ,"baseline":baseline,"trace_sha256":neutral["trace_sha256"],
       "step_branch":neutral["step_branch"],"configurations":modes,"rank":crossings,
       "assumptions":experiment,"measured_backend_64B_requests":used,
       "warm_compared_independent_recipes":list(lock["direct_ops"]),
       "tested_direct_operator_variants":len(lock["mappers"])*len(lock["direct_ops"]),
       "full_evaluations":len(experiment["traversal"])})

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("seal","run"))
    args=p.parse_args()
    {"seal":seal,"run":run}[args.phase]()

