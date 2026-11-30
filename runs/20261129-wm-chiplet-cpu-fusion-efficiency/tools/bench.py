"""Two isolated prediction passes with the same frozen algorithms. Recompute structural inputs five times in the ablation."""
from concurrent.futures import ThreadPoolExecutor
from ctx import *
from math import isclose

def sensitivities(prepared,q):
    _,ends,bounds,_,_,_,levels,_=prepared
    cumulative=[(s+q-1)//q for s in ends];sq=[b-a for a,b in zip([0]+cumulative[:-1],cumulative)]
    def surfaces(key):
        bound,lq=bounds[key]
        other=list(map(max,bound,sq));total=list(map(max,other,lq))
        return other,[a-b for a,b in zip(total,other)]
    hot,hq=surfaces(("all_l1",True));src,sqcost=surfaces(("source_hit",True))
    return [sum(max(0,a-b) for a,b in zip(src,hot)),sum(max(0,a-b) for a,b in zip(sqcost,hq)),levels["ram"]]
def worker(mode,f):
    import shape_model as m
    folder=TMP/("bench_"+mode); cold=TMP/"cold"
    m.OLD=cold;m.CON=cold;m.OUT=folder
    original=m.solve;features={}
    def trace_features(imm,q):
        features[q]=sensitivities(imm,q)
        return original(imm,q)
    m.solve=trace_features
    m.run(f,mode)
    save(folder/(f+"_legacy_sensitivities.json"),features)
def baseline():
    from forecast import fraction,interpolate,reference
    dev={c["family"]:c for c in read(P2/"106/cases.json")}
    g={q:reference(RAW/f"cal_sq{q}/reference.json") for q in LOCK["cal_sq"]};rows={}
    for c in read(P2/"137/cases.json"):
        d=dev[c["family"]];ratio=c["rows"]/d["rows"];a,b=[g[q][d["id"]] for q in (4,32)]
        rows[c["id"]]={}
        for q in LOCK["sq"]:
            f=max(0.,min(1.,fraction(1/q,1/4,1/32)))
            rows[c["id"]][str(q)]={"sim_inverse":ratio*interpolate(a,b,f),
                "sim_nearest":ratio*(a if abs(q-4)<abs(q-32) else b)}
    return rows
def bench(mode):
    import forecast as model
    import layout
    assert (OUT/"COLD_REBUILD.json").exists()
    t=time.perf_counter();folder=TMP/("bench_"+mode);folder.mkdir()
    policy=(("cal_ln",27),("cal_mul",28))
    def lane(z):
        f,cpu=z;start=time.perf_counter()
        cmd(["taskset","-c",cpu,sys.executable,"-B",__file__,mode,f])
        return f,time.perf_counter()-start
    with ThreadPoolExecutor(2) as ex:shape_by_template=dict(ex.map(lane,policy))
    shapes=time.perf_counter()-t
    start=time.perf_counter();reps=1 if mode=="reuse" else len(LOCK["sq"])
    for seed in (106,137):
        previous=None
        for k in range(reps):
            res=layout.layout(seed,"bench_"+mode)
            if previous:assert previous["cases"]==res["cases"] and previous["stack"]==res["stack"]
            previous=res
        save(folder/f"layout_{mode}_{seed}.json",{**res,"replays":reps})
    elapsed_layout=time.perf_counter()-start
    start=time.perf_counter(); model.OUT=folder
    values=model.forecast(mode)
    elapsed_proj=time.perf_counter()-start
    elapsed=time.perf_counter()-t
    locked=read(OUT/"FORECAST_SEAL.json")["predictions"]
    assert values==locked
    t2=time.perf_counter(); sim_only=baseline();baseline_s=time.perf_counter()-t2
    assert all(all(row[k]==locked[c][q][k] for k in row) for c,qs in sim_only.items() for q,row in qs.items())
    save(OUT/f"BENCH_{mode}.json",{"mode":mode,"wall_s":elapsed,"shape_two_lanes_s":shapes,"shape_process_s_by_template":shape_by_template,
      "address_layout_s":elapsed_layout,"projection_s":elapsed_proj,"sim_only_projection_s":baseline_s,
      "identical_cells":sum(map(len,values.values())),"rebuilds_per_class":reps,"capacity_schedules_per_class":len(LOCK["sq"]),
      "three_legacy_coefficient_sensitivities":{n:read(folder/(n+"_legacy_sensitivities.json")) for n,_ in policy},
      "source":"Independently rebuilt macro/dependency/IR bytes; same queue, cache and prediction code as first seal."})
if __name__=="__main__":
    mode=sys.argv[1];assert mode in ("reuse","noreuse")
    if len(sys.argv)==3:worker(mode,sys.argv[2])
    else:bench(mode)
