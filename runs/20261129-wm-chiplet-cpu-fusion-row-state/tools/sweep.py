"""Isolated two-lane evaluation. Only immutable dependency/operand work may be shared."""
from concurrent.futures import ThreadPoolExecutor
from ctx import *
import prediction
import layout
def worker(mode,name):
    import shape_model as model
    # Byte-verified, newly rebuilt offline traces and original analytical executable compiled from source.
    model.OLD=TMP/"cold";model.CON=TMP/"cold"
    model.run(name,mode)
def run(mode):
    assert mode in ("reuse","noreuse")
    assert (OUT/"COLD_REBUILD.json").is_file()
    if mode=="noreuse":assert (OUT/"FORECAST_SEAL.json").is_file()
    start=time.perf_counter()
    def lane(job):
        i,f=job;t=time.perf_counter()
        cmd(["taskset","-c",LOCK["budget"]["host_cpus"][i],sys.executable,"-B",__file__,mode,f])
        return f,time.perf_counter()-t
    with ThreadPoolExecutor(2) as pool:elapsed=dict(pool.map(lane,enumerate(("cal_ln","cal_mul"))))
    shape_wall=time.perf_counter()-start;t=time.perf_counter()
    reps=1 if mode=="reuse" else len(LOCK["sq"])
    for s in (LOCK["development_seed"],LOCK["holdout_seed"]):
        previous=None
        for _ in range(reps):
            x=layout.layout(s,mode)
            if previous:assert x["cases"]==previous["cases"] and x["stack"]==previous["stack"]
            previous=x
        save(OUT/f"layout_{mode}_{s}.json",{**previous,"replays":reps})
    first=read(P2/str(LOCK["development_seed"])/"cases.json")[0]
    matched={}
    for rows in LOCK["row_counts"]:
        previous=None
        for _ in range(reps):
            current=layout.layout(LOCK["development_seed"],f"{mode}_n{rows}",[{**first,"rows":rows}])
            if previous:assert current["cases"]==previous["cases"]
            previous=current
        matched[rows]=previous["cases"][first["id"]]
    save(OUT/f"factor_layout_{mode}.json",matched)
    layout_s=time.perf_counter()-t;t=time.perf_counter()
    values=prediction.forecast(OUT,mode)
    project_s=time.perf_counter()-t; elapsed_all=time.perf_counter()-start
    if mode=="reuse":save(OUT/"predictions_reuse.json",values)
    else:assert values==read(OUT/"FORECAST_SEAL.json")["predictions"]
    save(OUT/f"BENCH_{mode}.json",{"wall_s":elapsed_all,"template_two_lanes_s":shape_wall,"template_processes_s":elapsed,"layout_s":layout_s,"projection_s":project_s,"all_prediction_cells":sum(map(len,values.values())),"operand_replays_per_seed":reps,
        "thermal_state":"same installed local CPU host, identical affinity and simultaneous worker limit; no CPU-frequency control"})
if __name__=="__main__":
    if len(sys.argv)==3:worker(sys.argv[1],sys.argv[2])
    else:run(sys.argv[1])

