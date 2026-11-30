"""Lock the same-work SQ interventions and score the read-only gem5 observations."""
import argparse
from collections import Counter, defaultdict
import statistics
import struct
import subprocess
import sys

from common import *

sys.path.insert(0,str(CPU/"tools"))
import wm_run as original
from capture import groups
from hpcg_labels import committed_macros, first_in_region
from prefetch_context import stats_block
from split_backend import inputs
from time_primary import core

SQ=struct.Struct("<QQQQIHBB")
PROFILE=CONF/"CPU_SQ_ARCHITECTURES.json"
BASE=OUT/"CPU_BASE_FORECAST.json"
RESULT=CPU/"raw/P4/guest_output.bin"
REF=CPU/"derived/gem5_reference.json"
PROBE=WORK/"sq_probe.so"
FUGUEST=CPU/"derived/walker_layernorm_functional.json.gz"
TX=CPU/"derived/qualified_body_transactions.json.gz"
LIMIT=read(CONF/"ROUND_GATE.json")["queue_budgets"]["cpu"]

def shapes():
    return LIMIT["development_sizes"]+LIMIT["holdout_sizes"]

def create_profiles():
    src=read(CPU/"configs/ARCHITECTURES.json")
    base=src["profiles"]["xeon_proxy"]
    src["profiles"]={f"sq{n}":{**base,"store_queue":n} for n in shapes()}
    return src

def scheduling(definition,binary,cols,launch_name):
    base=CPU/"configs/schedule_public_o3.txt"
    data=base.read_text().splitlines()
    assert len(data)==7 and int(data[5].split()[8])==32
    rows=[]
    for ix,n in enumerate(cols):
        for mode in (0,1):
            cells=data[5+mode].split()
            cells[0]=str(ix)
            cells[8]=str(n)
            rows.append(" ".join(cells))
    p=CONF/f"{launch_name}_cpu_schedule.txt"
    with p.open("x") as out:
        out.write("\n".join([*data[:5],*rows])+"\n")
    argv=[str(binary),str(CPU/"derived/walker_layernorm.ir.gz"),str(p),*definition]
    raw=RAW/f"{launch_name}_cpu_supply.log"
    print(argv,flush=True)
    with raw.open("x") as outs:
        subprocess.run(argv,check=True,stdout=outs,stderr=subprocess.STDOUT)
    records=[json.loads(line) for line in raw.read_text().splitlines()]
    assert len(records)==2*len(cols)
    by={}
    for row in records:
        by.setdefault(cols[row["case"]],{})[row["mode"]]=row
    assert all(set(x)=={0,1} for x in by.values())
    return by

def forecasts(cols,measured=None):
    cfg=read(PROFILE)
    timings=read(CPU/"configs/TIMING.json")["units"]
    hit=read(CPU/"configs/CACHE_SERVICE.json")
    service=read(original.RELEASE/"configs/SERVICE_AND_RELEASE.json")
    service["resident_read_cycles"]=hit["resident_ready_hit_cycles"]
    weights=read(original.BASE/"derived/calibration.json")["coefficients"]
    t=read(FUGUEST)
    body=list(groups(CPU/"derived/walker_layernorm_body_uops.tsv.gz"))[:len(t["instructions"])]
    memory=read(TX)
    binary=CONCORDE/"tools/continuous_events" if measured is None else WORK/"continuous_sq"
    changes=[] if measured is None else [str(measured["l1_hit_cycles"]),str(measured["ack_to_next_accept_cycles"])]
    points=scheduling(changes,binary,cols,"baseline" if measured is None else "measured_reply")
    result={}
    if measured is not None:
        service["write_service_cycles"]["l1d"]=measured["l1_hit_cycles"]
        import sq_analytical_release
        core.__globals__["queue_schedule"]=sq_analytical_release.queue_schedule
        service["stage"]["writeResponseToNextSendCycles"]=measured["ack_to_next_accept_cycles"]
    for n in cols:
        design=cfg["profiles"][f"sq{n}"]
        args=inputs(t,body,memory,design,cfg,timings,hit)
        b=core(*args,design,service,weights,len(body))
        r,h=(points[n][m]["cycles"] for m in (0,1))
        result[str(n)]={"B":b,"R":r,"H":h,"predicted_cycles":b+r-h,"standalone_cycles":r}
    return result

def prepare():
    verify_pins(read(RUN/"manifest.start.json")["pins"])
    assert not starts("o3_joint")
    write(PROFILE,create_profiles())
    p=forecasts(shapes())
    historic=read(CPU/"derived/concorde_prediction.json")["cycles"]
    assert abs(p["32"]["predicted_cycles"]-historic)<1e-7,(p["32"],historic)
    write(BASE,{"forecast":p,"sq_profiles_sha256":digest(PROFILE),"scope":"Unchanged public Concorde formulation; same real input and functional trace."})
    print("Original forecast frozen",p)

def sim(n):
    assert n in shapes() and len(starts("o3_joint"))<=LIMIT["o3_starts_max"]
    assert digest(PROFILE)==read(BASE)["sq_profiles_sha256"]
    if n in LIMIT["holdout_sizes"]:
        assert (OUT/"CPU_CORRECTED_SEAL.json").is_file(),"seal the paired diagnosis and intervention forecasts first"
    dst=RAW/f"sq{n}"
    dst.mkdir()
    argv=[GEM5,"-d",dst,RUN/"tools/run_o3_sq.py",PROFILE,f"sq{n}",ELF,RESULT,
          original.PROBE,PROBE,str(LIMIT["events_limit_per_roi"])]
    print(list(map(str,argv)),flush=True)
    subprocess.run(list(map(str,argv)),check=True,cwd=RUN)

def percentile(values,p):
    if not values:
        return None
    ordered=sorted(values)
    return ordered[round(p*(len(ordered)-1))]

def integer(stats,name):
    v=stats.get(name)
    return int(v) if v is not None else None

def profile_evidence(n,t,transactions):
    directory=RAW/f"sq{n}"
    raw=RAW/f"o3_joint_{n}.log"
    m=next(json.loads(l) for l in reversed(raw.read_text().splitlines()) if l.startswith('{"profile":'))
    lo,hi=m["start_ps"],m["end_ps"]
    period=m["clock_period_ps"]
    assert m["profile"]==f"sq{n}" and (hi-lo)%period==0
    ini=original.config_dict((directory/"config.ini").read_text())
    store=ini["system.cpu"]
    other=read(PROFILE)["profiles"][f"sq{n}"]
    assert int(store["SQEntries"])==other["store_queue"]==n and store["needsTSO"]=="true"
    stats=stats_block((directory/"stats.txt").read_text(),hi-lo)
    assert int(stats["simInsts"])==read(REF)["retired_with_markers"]
    assert int(stats["system.cpu.numCycles"])==m["cycles"]==(hi-lo)//period
    if n==32:
        assert m["cycles"]==read(REF)["target_cycles"]
    assert (directory/"result.bin").read_bytes()==RESULT.read_bytes()
    adapter_m={"trace_begin_tick":0,"roi_begin_tick":lo,"roi_end_tick":hi,"ticks_per_cycle":period,"probe_records":m["commit_observer_records"]}
    reps={e["pc"] for e in t["setup"] if e.get("repeat_iteration")==0}
    commit=iter(committed_macros(directory/"commits.gz",adapter_m,reps))
    first=first_in_region(commit,t["roi"][0])
    stores=0
    for trace,tx in zip(t["instructions"],transactions):
        cnt=sum(z[4] for z in tx)
        assert first[0]==trace["pc"] and cnt==first[2] and lo<=first[1]*period<=hi
        stores+=cnt
        first=next(commit)
    assert stores==read(REF)["store_micro_ops_in_body"] and first[0]==t["roi"][1]
    for _ in commit:
        pass

    hms={}
    live=defaultdict(dict)
    queues=[]
    counters=Counter()
    timings=defaultdict(list)
    qhist=Counter()
    prev_tick=-1
    with gzip.open(directory/"stores.gz","rb") as fd:
        for tick,seq,address,req,by,sq,aux,flag in SQ.iter_unpack(fd.read()):
            k=chr(flag)
            assert sq<=n and tick>=prev_tick,(sq,n,tick,prev_tick)
            prev_tick=tick
            if k=="Q":
                if lo<tick<=hi:
                    queues.append((tick,sq,aux))
                    qhist[sq]+=1
                continue
            if k in "NIC":
                live[seq][k]=tick
                live[seq]["pc"]=address
            elif k in "HM":
                assert req
                hms[req]=(tick,address,by,k)
            elif k=="A":
                live[seq].setdefault("responses",[]).append((tick,req,address,by))
            else:
                raise ValueError(k)
            if lo<=tick<hi:
                counters[k]+=1
    order=[]
    for seq,e in live.items():
        c=e.get("C")
        if c is None or not lo<=c<hi:
            continue
        assert e.get("N",c)<=e.get("I",c)<=c
        if "I" in e:
            timings["dispatch_to_commit"].append((c-e["I"])/period)
        for a,key,addr,by in e.get("responses",[]):
            if key in hms:
                h,pa,bp,k=hms[key]
                assert pa==addr and by==bp and c<=h<=a
                timings["commit_to_accept"].append((h-c)/period)
                timings["accept_to_ack_"+k].append((a-h)/period)
                if k=="H":
                    order.append((h,a,seq))
    order.sort()
    # Use adjacent independent requests in the actual acceptance order. At least
    # one later store had already committed when the previous response arrived.
    for (hs,ae,_),(nxt,_,seq) in zip(order,order[1:]):
        if hs<nxt and ae<=nxt and live[seq]["C"]<ae:
            timings["ack_to_next_backlogged_hit_accept"].append((nxt-ae)/period)
    assert sum(qhist.values())>=m["cycles"]-1,(qhist,m)
    assert len(timings["accept_to_ack_H"])>stores*0.90,(len(order),stores)
    hist=Counter(timings["accept_to_ack_H"])
    gap=Counter(timings["ack_to_next_backlogged_hit_accept"])
    assert hist and gap
    c={"profile":n,"cycles":m["cycles"],"body_macros":len(t["instructions"]),"body_stores":stores,
       "output_matches":True,"probe_input_scope":"same true step-zero LayerNorm ELF and operand bytes",
       "SQ_full_samples":qhist[n],"SQ_samples":len(queues),"SQ_maximum":max(qhist),
       "SQFullEvents":integer(stats,"system.cpu.rename.SQFullEvents"),
       "LQFullEvents":integer(stats,"system.cpu.rename.LQFullEvents"),
       "l1d_demand_misses":integer(stats,"system.cpu.dcache.demandMisses::total"),
       "retired_store_event_counts":dict(counters),
       "timings_cycles":{k:{"n":len(v),"p05":percentile(v,.05),"median":percentile(v,.5),
                            "p95":percentile(v,.95),"histogram":{str(x):v.count(x) for x in sorted(set(v))} if k in
                            ("accept_to_ack_H","ack_to_next_backlogged_hit_accept") else None}
                         for k,v in timings.items()},
       "raw_store_probe_sha256":digest(directory/"stores.gz")}
    return c

def collect(ns):
    t=read(FUGUEST)
    tx=read(TX)
    return {str(n):profile_evidence(n,t,tx) for n in ns}

def development():
    r=collect(LIMIT["development_sizes"])
    write(OUT/"CPU_SQ_DEV_OBSERVATIONS.json",r)
    for key,obj in r.items():
        print(key,obj["cycles"],"full occup.",obj["SQ_full_samples"],
              "hit",obj["timings_cycles"]["accept_to_ack_H"]["median"],
              "backlogged ack gap",obj["timings_cycles"]["ack_to_next_backlogged_hit_accept"]["median"],flush=True)

def describe_final():
    raw={**read(OUT/"CPU_SQ_DEV_OBSERVATIONS.json"),**collect(LIMIT["holdout_sizes"])}
    sealed=read(OUT/"CPU_CORRECTED_SEAL.json")
    prediction=read(BASE)["forecast"]
    prior=sealed["predictions"]
    result=[]
    for n in sorted(raw,key=int):
        ref=raw[n]
        seen= int(n) in LIMIT["development_sizes"]
        actual=ref["cycles"]
        a,p=prediction[n]["predicted_cycles"],prior.get(n,{}).get("predicted_cycles")
        result.append({"sq":int(n),"group":"diagnosis" if seen else "heldout_capacity","gem5_cycles":actual,
                       "prior_cycles":a,"candidate_cycles":p,
                       "prior_signed_pct":100*(a/actual-1),"candidate_signed_pct":100*(p/actual-1) if p is not None else None,
                       "full_occupancy_cycles":ref["SQ_full_samples"],"rename_full_count":ref["SQFullEvents"],
                       "hot_write_response_cycles":ref["timings_cycles"]["accept_to_ack_H"]["median"],
                       "already_commit_backlogged_gap_cycles":ref["timings_cycles"]["ack_to_next_backlogged_hit_accept"]["median"]})
    held=[row for row in result if row["group"]=="heldout_capacity"]
    result_success=all(row["candidate_signed_pct"] is not None and abs(row["candidate_signed_pct"])<=5 for row in held)
    write_csv(OUT/"CPU_SQ_COMPARISON.csv",result)
    write(OUT/"CPU_SQ_FINAL.json",{"reference_profiles":raw,"compared":result,"heldout_admission":result_success,
          "scope":"Qualified real LayerNorm ROI x8, only SQ capacities change; CPU time is an all-in kernel interval and is not double counted with modeled CPU DRAM.",
          "prospective_correction":sealed["mechanism"],"new_fitted_coefficients":0})
    print(result,flush=True)

def main():
    c=argparse.ArgumentParser()
    c.add_argument("step",choices=("prepare","sim","development","final"))
    c.add_argument("--sq",type=int)
    a=c.parse_args()
    {"prepare":prepare,"sim":lambda:sim(a.sq),"development":development,"final":describe_final}[a.step]()

if __name__=="__main__":
    main()

