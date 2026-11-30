"""Conditionally integrate the qualified shared port and compare the new complete window."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from heapq import heappush, heappop
import importlib.util
import sys
from time import perf_counter_ns

from base import *
sys.path.insert(0,str(JOINT/"tools"))
import clocked_reference as stock

INTENTS=OUT/"WALKER119_RECIPES.json"
SEAL=CONF/"WALKER_TIMING_SEAL.json"
MAPPER="MOP4CLXOR"

def load_ddr():
    with (JOINT/"derived/DDR_SERVICE_ERRORS.csv").open(newline="") as f:
        data={(int(r["tile"]),r["direction"],int(r["length_B"])):int(r["service_cycles"])
              for r in csv.DictReader(f) if r["mapper"]==MAPPER}
    admission=read(JOINT/"derived/DDR_SERVICE_ADMISSION.json")["map_direction_scores"][MAPPER]
    assert all(r["heldout_length"]["reference_admits_structural_service"] for r in admission.values())
    return data

def adapted_reference():
    p=JOINT/"tools/clocked_reference.py"
    src=p.read_text()
    before="    active={}\n"
    assert src.count(before)==1
    src=src.replace(before,"    active={}\n    accept_after={}\n")
    before="            del active[port]\n            if stage+1<len(STAGES):"
    assert src.count(before)==1
    src=src.replace(before,
       '            del active[port]\n            if port=="dma":\n                accept_after[port]=now+service.edge[port]\n'
       '            if stage+1<len(STAGES):')
    before="            tick=next_edge(now,period)"
    assert src.count(before)==1
    src=src.replace(before,"            tick=next_edge(max(now,accept_after.get(port,now)),period)")
    tool=WORK/"clocked_window_reference.py"
    with tool.open("x") as f:
        f.write(src)
    return tool

def check_shapes(tracks, rtl, ddr):
    missing=Counter()
    for t in tracks.values():
        for geom in t["classes"].values():
            for block in geom:
                array=("array",",".join(map(str,block["shape"])))
                if array not in rtl:
                    missing["array:"+array[1]]+=1
                for d in ("read","write"):
                    length=block[d+"_B"]
                    key=f"dma_{d}:{length}"
                    if ("dma",key) not in rtl:
                        missing[key]+=1
                    if (block["tile"],d,length) not in ddr:
                        missing[f'ddr:{block["tile"]}:{d}:{length}']+=1
    return dict(missing)

def seal():
    assert not started("compare_walker_windows")
    verify(read(OUT/"NEW_WALKER_IR_SEAL.json")["pins"])
    memory=JOINT/"runtime/work"
    ddr=load_ddr()
    shapes=stock.local_rtl_cycles()
    neutral=read(INTENTS)
    missing=check_shapes(neutral["tracks"],shapes,ddr)
    assert not missing,missing
    rtl=read(OUT/"NPU_SHARED_ADMISSION.json")
    cpu=read(OUT/"CPU_HOLDOUT_ADMISSION.json")
    adapter=adapted_reference()
    modes=["prior_nominal","admitted_shared","component_reference"] if rtl["admitted"] else ["prior_nominal","component_reference"]
    jobs=len(modes)*2
    limits=read(LOCK)["budget"]["window"]
    assert jobs<=limits["event_evaluations_max"] and neutral["planned_stock_requests_64B"]<=limits["stock_RAM_requests_64B_max"]
    binding=[INTENTS,OUT/"NPU_SHARED_ADMISSION.json",OUT/"CPU_HOLDOUT_ADMISSION.json",
             CONF/"effective_A.json",CONF/"effective_B.json",adapter,RUN/"tools/eval_new_window.py",
             JOINT/"derived/DDR_SERVICE_ERRORS.csv",JOINT/"derived/DDR_SERVICE_ADMISSION.json",
             JOINT/"configs/STORAGE_REFERENCE_LOCK.json",JOINT/"tools/clocked_reference.py",
             JOINT/"configs/DDR_MOP4CLXOR.yaml",memory/"libddr_reference.so",
             memory/"ramulator2-src/libramulator.so",NPU/"derived/RTL_SERVICE_ERRORS.csv"]
    write(SEAL,{"input_pins":pins(binding),"npu_admitted":rtl["admitted"],
       "updated_resource":"A station releases its data at the status cycle; the next DMA acceptance starts at least one DMA cycle later.",
       "applies_to":"Same single-owner, one-descriptor DMA, nonoverlapped within Tile, matched SRAM packing and prior ideal local service keys.",
       "CPU_p4_update_applied":False,"CPU_small_slice_gate_passed":cpu["admitted"],
       "CPU_scope":"The new real section covers 16 out of 512 rows. The rest of the CPU is the existing common model. All complete conditional times retain uncertainty.",
       "reference_scope":"Same actual geometry with independent per-cycle port completion and request/response ordering, matched prior local RTL cycles, and stock DDR. Fresh stateful DDR on the structurally selected recipes, isolated prior descriptor references for remaining exact keys. D2D/CDC/gigahertz are assumed.",
       "absolute_chiplet_status":"uncalibrated","unsupported_reference_keys":missing,
       "mode_budget":modes,"evaluation_count":jobs,"mapper":MAPPER,
       "stateful_recipe_signatures":neutral["stock_stateful_recipes"]})
    print("Frozen window evaluation",jobs,MAPPER,"and matched scope",flush=True)

def analytic_schedule(blocks,service,dma_gap):
    """Earliest eligible reservation ordered by readiness and declared tie policy."""
    q=[]
    free={}
    first={}
    next_block={}
    last={}
    for n,b in enumerate(blocks):
        t=b["tile"]
        if t in last:
            next_block[last[t]]=n
        first.setdefault(t,n)
        last[t]=n
    for n in first.values():
        heappush(q,(0,0,n,0))
    elapsed=0
    total_wait=0
    uses=0
    while q:
        _,ready,n,stage=heappop(q)
        block=blocks[n]
        port=stock.SHARED_PORTS.get(stage,f'npu{block["tile"]}')
        period=service.clock(port,stage)
        begin=stock.next_edge(max(ready,free.get(port,0)),period)
        priority=begin,ready,n,stage
        if q and priority>q[0]:
            heappush(q,priority)
            continue
        dt,_=service(block,stage,port,begin)
        end=begin+dt
        free[port]=end+(dma_gap*period if port=="dma" else 0)
        elapsed=max(elapsed,end)
        uses+=1
        if port=="dma":
            total_wait+=begin-stock.next_edge(ready,period)
        if stage<7:
            heappush(q,(end,end,n,stage+1))
        elif n in next_block:
            heappush(q,(end,end,next_block[n],0))
    assert uses==len(blocks)*len(stock.STAGES)
    return elapsed,total_wait

def reference_case(blocks,hw,table,rtl,ddr_lock,clocked,live):
    args=(hw,"reference",MAPPER,ddr_lock,rtl,table,{"read":True,"write":True})
    if live:
        memory=stock.LiveMemory(MAPPER,ddr_lock["tile_regions_stride_B"])
        with closing(memory):
            span,totals,rows=clocked.simulate(blocks,stock.Service(*args,live=memory))
    else:
        span,totals,rows=clocked.simulate(blocks,stock.Service(*args))
    waits=sum(totals[k]["fifo_wait_ticks"] for k in ("dma_read","dma_write"))
    return span,waits,rows

def combine(geometry,source,cpu):
    npu=[0]*len(cpu)
    waits=0
    for node in geometry["sequence"]:
        cycles,queue=source[node["recipe"]]
        npu[node["step"]]+=cycles
        waits+=queue
    return {"npu_path_s":sum(npu)/stock.HZ,"CPU_proxy_plus_NPU_path_s":(sum(cpu)+sum(npu))/stock.HZ,
            "dma_total_fifo_wait_s":waits/stock.HZ,"npu_by_step_s":[t/stock.HZ for t in npu]}

def compare():
    check=read(SEAL)
    verify(check["input_pins"])
    cfg=read(LOCK)["budget"]["window"]
    assert list(e["id"] for e in started("compare_walker_windows"))==["compare_walker_windows"]
    tool=WORK/"clocked_window_reference.py"
    spec=importlib.util.spec_from_file_location("clocked_with_dma_turnaround",tool)
    clocked=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(clocked)
    assert clocked.HZ==stock.HZ
    neutral=read(INTENTS)
    rtl=stock.local_rtl_cycles()
    table=load_ddr()
    lock=read(JOINT/"configs/STORAGE_REFERENCE_LOCK.json")
    mapped=neutral["tracks"]
    cpu=[x*(stock.HZ//neutral["cpu_source_tick_hz"]) for x in neutral["cpu_common_proxy_ticks"]]
    steps=neutral["action_paths"]
    assert len(cpu)==len(steps)==32
    live_keys=set(check["stateful_recipe_signatures"])
    assert live_keys==set(neutral["stock_stateful_recipes"])
    measured={}
    direct={}
    inc=0
    results={}
    stocks=[]
    for label in ("A","B"):
        m=mapped[label]
        hw=read(CONF/f"effective_{label}.json")["effective"]["hardware"]
        modes=check["mode_budget"]
        results[label]={}
        for stage in modes:
            elapsed=perf_counter_ns()
            wins={}
            for sig,blocks in m["classes"].items():
                assert all(32*((b["read_B"]+31)//32+(b["write_B"]+31)//32)<=hw["npu_sram_bytes_per_tile"] for b in blocks)
                if stage=="component_reference":
                    if sig not in measured:
                        span,w,rows=reference_case(blocks,hw,table,rtl,lock,clocked,sig in live_keys)
                        measured[sig]=span,w
                        if sig in live_keys:
                            count=sum(r["lines"] for r in rows.values() if "lines" in r)
                            inc+=count
                            assert inc<=cfg["stock_RAM_requests_64B_max"]
                            direct[sig]={"lines":count,"span_s":span/stock.HZ,"blocks":len(blocks)}
                            for (i,edge),row in rows.items():
                                if "last_response_cycle" in row:
                                    stocks.append({"recipe":sig,"block":i,"stage":stock.STAGES[edge],
                                       "lines":row["lines"],"first_accept":row["first_accept_cycle"],
                                       "last_response":row["last_response_cycle"],"backpressure":row["controller_backpressure"]})
                            print("stock controller heldout recipe",sig,len(blocks),count,flush=True)
                    wins[sig]=measured[sig]
                else:
                    service=stock.Service(hw,"analytical",MAPPER,lock,rtl,table,{"read":True,"write":True})
                    wins[sig]=analytic_schedule(blocks,service,int(stage=="admitted_shared"))
            data=combine(m,wins,cpu)
            data["process_elapsed_wall_ns"]=perf_counter_ns()-elapsed
            data["fresh_stock_recipe_use_count"]=sum(x["recipe"] in live_keys for x in m["sequence"])
            results[label][stage]=data
    assert inc==neutral["planned_stock_requests_64B"] and len(direct)==len(live_keys)
    write_rows(RAW/"P3/WALKER119_STATEFUL_DDR.csv",stocks)
    comparisons=[]
    for mode in check["mode_budget"]:
        a=results["A"][mode]["npu_path_s"]
        b=results["B"][mode]["npu_path_s"]
        comparisons.append({"mode":mode,"A_minus_B_s":a-b,"B_lower":a>b,
                            "lower_npu_path_pct":100*(a-b)/a})
    components={}
    for label,cell in results.items():
        t=cell["component_reference"]["npu_path_s"]
        components[label]={mode:(cell[mode]["npu_path_s"]/t-1)*100
                           for mode in check["mode_budget"] if mode!="component_reference"}
    rows=[]
    for label,cell in results.items():
        for mode,d in cell.items():
            for i,(path,t) in enumerate(zip(steps,d["npu_by_step_s"])):
                rows.append({"candidate":label,"mode":mode,"step":i,"natural_path":path,
                   "npu_path_s":t,"shared_CPU_proxy_s":cpu[i]/stock.HZ})
    write_rows(OUT/"WALKER119_PER_STEP.csv",rows)
    write(OUT/"WALKER119_COMPARISON.json",{"whole_target_absolute_status":"uncalibrated",
        "scope":check["reference_scope"],"CPU_remains_common_under_serial_ATen":True,
        "CPU_actual_coverage_s":None,"source_trajectory_sha256":neutral["trace_sha256"],
        "action_path_counts":dict(Counter(steps)),"wal":results,"rank":comparisons,
        "signed_component_path_errors_pct":components,"applied_guard":check["npu_admitted"],
        "CPU_term_used_for_proxy_only_s":sum(cpu)/stock.HZ,"physical_work":{k:v["work"] for k,v in mapped.items()},
        "new_stateful_stock_DDR":direct,"consumed_DDR_requests_64B":inc,"full_evaluations":check["evaluation_count"]})
    print("New window 32 steps",comparisons,components,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("seal","compare"))
    {"seal":seal,"compare":compare}[p.parse_args().mode]()
