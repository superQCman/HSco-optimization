"""Independent single-purpose predictors and their elapsed time; use no target timing files."""
from ctx import *
import prediction
from forecast import structural,entry
m0=time.perf_counter(); baseline=prediction.sim_only();sim_time=time.perf_counter()-m0
t=time.perf_counter();shapes={f:read(OUT/f"reuse_{f}.json")["points"] for f in ("cal_ln","cal_mul")}
dev={c["family"]:c for c in read(P2/"106/cases.json")};layouts={s:read(OUT/f"layout_reuse_{s}.json") for s in (106,139)}
shapes["template_accesses"]={f:layouts[106]["cases"][dev[k]["id"]] for f,k in (("cal_ln","ln_small"),("cal_mul","mul_small"))}
pure={};assert not layouts[139]["stack"]["second_miss"]
for c in read(P2/"139/cases.json"):
    pure[c["id"]]={str(q):structural(c,q,layouts[139]["cases"][c["id"]],shapes) for q in LOCK["sq"]}
pure_time=time.perf_counter()-t
f=read(OUT/"FORECAST_SEAL.json")["predictions"]
assert all(all(all(value==f[c][q][k] for k,value in row.items()) for q,row in points.items()) for c,points in baseline.items())
assert all(pure[c][q]==f[c][q]["pure"] for c in pure for q in pure[c])
save(OUT/"BASELINE_BENCH.json",{"sim_only_wall_s":sim_time,"five_sim_only_cells_each":sum(map(len,baseline.values())),"pure_projection_wall_s":pure_time,"pure_cells_without_local_gem5_labels":sum(map(len,pure.values()))})

