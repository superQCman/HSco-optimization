"""Freeze all holdout forecasts using exclusively functional inputs and the other seed's four anchors."""
from datetime import datetime, timezone
from time import perf_counter_ns
from paths import *

def main():
    assert not any(row["id"].startswith("job_test_") for row in ledger())
    verify(read(RUN/"manifest.start.json")["input_pins"])
    families={c["family"]:c for c in CASES.values() if c["split"]=="calibration"}
    trained={}
    pinned=[CONF/"ROUND_LOCK.json",CONF/"ARCH.json",RUN/"tools/forecast.py",RUN/"tools/model.py",
            RUN/"tools/measure.py",RUN/"tools/run_cells.py",RUN/"tools/prepare_guests.py",RUN/"tools/layernorm_rows.cpp",
            RUN/"tools/paths.py",RUN/"manifest.start.json",CON/"tools/continuous_events"]
    records={}
    for name,case in CASES.items():
        path=OUT/name/"analytical.json"
        obj=read(path)
        verify(obj["input_pins"])
        records[name]=obj["points"]
        pinned.append(path)
    for case in families.values():
        name=case["id"]
        for q in LOCK["calibration_sq"]:
            path=RAW/name/f"sq{q}"/"evidence.json"
            ref=read(path)
            assert ref["role"]=="cal" and ref["case"]==name and case["seed"]==106
            trained[(name,q)]=ref["cycles"]
            pinned.append(path)
    start=perf_counter_ns()
    result={}
    for name,case in CASES.items():
        if case["split"]!="heldout": continue
        d=families[case["family"]]
        assert case["seed"]!=d["seed"]
        ratio=(case["rows"]*LOCK["timed_calls"])/(d["rows"]*LOCK["timed_calls"])
        result[name]={}
        for q in LOCK["test_sq"]:
            k=LOCK["anchor_for_sq"][str(q)]
            pure=records[name][str(q)]["cycles"]
            anchor_pure=records[d["id"]][str(k)]["cycles"]
            gem=trained[d["id"],k]
            result[name][q]={"pure":pure,"anchor":d["id"],"anchor_sq":k,"anchor_gem5":gem,
                "anchor_pure":anchor_pure,"executed_row_ratio":ratio,"fused":pure+ratio*(gem-anchor_pure),
                "sample_only":ratio*gem,"target_structural_difference":pure-ratio*anchor_pure}
    elapsed=perf_counter_ns()-start
    assert sum(len(v) for v in result.values())==12
    save(OUT/"PREDICTION_SEAL.json",{"utc":datetime.now(timezone.utc).isoformat(),"predictions":result,
         "fusion_only_ns":elapsed,"new_fitted_coefficients":0,"heldout_O3_starts":0,"input_pins":pins(pinned)})
    print("Sealed 12 cells, four other-seed anchors, including four unseen SQ48 predictions.")
if __name__=="__main__": main()
