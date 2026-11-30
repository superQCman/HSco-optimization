"""The reused historical endpoints are development-only; verify independently against fresh measurements."""
from ctx import *
old=RUNS/"20261129-wm-chiplet-cpu-fusion-efficiency"
def rows(path):
    return [(v["id"],v["begin"],v["end"]) for v in read(path)["rows"]]
pairs={}
for q in LOCK["cal_sq"]:
    a=old/f"raw/P4/clean_cal_sq{q}/reference.json";b=RAW/f"cal_sq{q}/reference.json"
    assert rows(a)==rows(b)
    pairs[q]={"source_hash":sha(a),"new_hash":sha(b),"exact_timed_intervals":len(rows(b))}
save(OUT/"ANCHOR_IDENTITY.json",{"development_seed":106,"pins":pairs,"new_labels_for_test_capacities":sorted(set(LOCK["blind_sq"])&set(LOCK["cal_sq"]+LOCK["ln_cal_extra"]))})

