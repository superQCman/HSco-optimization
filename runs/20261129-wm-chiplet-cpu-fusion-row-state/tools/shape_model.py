"""Concorde B+R-H. Factor immutable bounds from all finite SQ-dependent work."""
from math import isclose
from ctx import *
sys.path.insert(0,str(TRI/"tools"))
import wm_run as prev
from capture import groups
from split_backend import inputs
from concorde_model import delta_cycles,schedule_queue
from release_model import queue_schedule

def prepare(name):
    p=OLD/"derived"/name
    trace=prev.read(p/(name+"_functional.json.gz")); N=len(trace["instructions"])
    rows=list(groups(p/(name+"_body_uops.tsv.gz")))[:N]
    tx=prev.read(p/"qualified_body_transactions.json.gz")
    cfg=read(CONF/"ARCH.json");arch=cfg["profiles"]["sq32"];pipe=read(OLD/"configs/TIMING.json")["units"]
    service=read(prev.RELEASE/"configs/SERVICE_AND_RELEASE.json");hit=read(TRI/"configs/CACHE_SERVICE.json")
    service["resident_read_cycles"]=hit["resident_ready_hit_cycles"]
    table,reads,slices,levels,hw=inputs(trace,rows,tx,arch,cfg,pipe,hit)
    stores=sorted(hw[2]); ends=[];i=0
    for win in slices:
        while i<len(stores) and stores[i]<win.stop:i+=1
        ends.append(i)
    for i in stores:
        assert hw[0][i].latency==1 and hw[0][i].load_line is None
    bounds={}
    ignored={"fetchWidth","fetch_buffers","icache_fills"}
    for mode in ("all_l1","source_hit"):
        ops,data=table[mode]
        lq=delta_cycles(schedule_queue(ops,reads,arch["load_queue"]),slices)
        for trimmed in (False,True):
            relevant=[v for k,v in data.items() if k!="uop_SQ" and not(trimmed and k in ignored)]
            bounds[(mode,trimmed)]=(list(map(max,zip(*relevant))),lq)
    base=queue_schedule(*hw,arch,service,False,False)["cycles_until_last_commit"]
    return N,ends,bounds,service,base,hw,levels,read(prev.BASE/"derived/calibration.json")["coefficients"]

def solve(prepared,q):
    N,ends,bounds,svc,base,hw,levels,w=prepared
    # Stores have unit latency and no load-line merging in the standalone SQ resource.
    # Its published ordered capacity envelope is ceil(cumulative stores/q).
    cum=[(s+q-1)//q for s in ends]
    sq=[v-z for v,z in zip(cum,[0]+cum[:-1])]
    def windows(key):
        bound,lq=bounds[key]
        other=list(map(max,bound,sq)); total=list(map(max,other,lq))
        return other,[a-b for a,b in zip(total,other)],sum(total)
    _,exposed,_=windows(("all_l1",False))
    hot,hq,floor=windows(("all_l1",True));src,sqcost,_=windows(("source_hit",True))
    cpu_floor=floor+w["independent_latency_cost"]*sum(max(0,a-b) for a,b in zip(src,hot))
    cpu_floor+=w["load_queue_cost"]*sum(max(0,a-b) for a,b in zip(sqcost,hq))+w["static_dram_demand_reads"]*levels["ram"]
    arch=read(CONF/"ARCH.json")["profiles"][f"sq{q}"]
    hotq=queue_schedule(*hw,arch,svc,True,False)["cycles_until_last_commit"]
    cold=hotq if all(v=="l1d" for v in hw[3].values()) else queue_schedule(*hw,arch,svc,True,True)["cycles_until_last_commit"]
    return cpu_floor+max(0,hotq-base-sum(exposed))+cold-hotq
def continuous(name,sizes):
    p=OLD/"derived"/name
    rows=(p/"schedule.txt").read_text().splitlines()
    lines=rows[:5]
    for j,q in enumerate(sizes):
        for mode in (0,1):
            data=rows[5+mode].split();data[0]=str(j);data[8]=str(q);lines.append(" ".join(data))
    dest=TMP/(name+"_schedule_"+"_".join(map(str,sizes))+".txt");dest.write_text("\n".join(lines)+"\n")
    result=cmd([CON/"tools/continuous_events",p/(name+".ir.gz"),dest],text=True,capture_output=True)
    parsed=[json.loads(l) for l in result.stdout.splitlines()]
    return {q:[parsed[2*j]["cycles"],parsed[2*j+1]["cycles"]] for j,q in enumerate(sizes)}
def run(name,mode):
    qs=LOCK["sq"];all_out={}
    common=prepare(name) if mode=="reuse" else None
    both=continuous(name,qs) if mode=="reuse" else None
    t=time.perf_counter()
    for q in qs:
        ready=common if common is not None else prepare(name)
        b=solve(ready,q);r,h=both[q] if both else continuous(name,[q])[q]
        all_out[q]={"B":b,"R":r,"H":h,"cycles":b+r-h}
    save(OUT/f"{mode}_{name}.json",{"points":all_out,"repeated_input_builds":1 if common else len(qs),
        "finite_queue_evaluations":len(qs),"query_loop_s":time.perf_counter()-t})
    archive=read(OLD/"derived"/name/"analytical.json")["points"]
    for q,v in archive.items():
        for key in ("B","R","H","cycles"):
            assert isclose(v[key],all_out[int(q)][key],abs_tol=1e-7),(q,key,v[key],all_out[int(q)][key])
    print(name,mode,[(q,round(v["cycles"],2)) for q,v in all_out.items()])
if __name__=="__main__":run(sys.argv[2],sys.argv[1])
