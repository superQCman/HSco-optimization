"""Independently check the new Walker capture and reuse its logical lowerer."""
from collections import Counter
import importlib.util
import sys

from base import *

sys.path.insert(0,str(P3/"model_snapshot"))
from signatures import rollout_bytes, rollout_digest, update_operator
from qualify_capture import compare_window

SOURCE=RAW/"P2/walker_119"
DEST=RUN/"workloads/tdmpc2_adarep"

def qualify(scenario):
    cap=read(SOURCE/"trace.json")
    pair=read(SOURCE/"paired.json")
    gate=read(SOURCE/"equivalence.json")
    assert scenario["seed"]==read(LOCK)["window"]["seed"] and pair["pass"]
    shapes=[hashlib.sha256() for _ in cap["steps"]]
    counts=Counter()
    with (SOURCE/"aten_calls.jsonl").open() as stream:
        for i,line in enumerate(stream):
            row=json.loads(line)
            assert row["event_id"]==i
            step=row["logical_step"]
            if row["name"].startswith("aten."):
                update_operator(shapes[step],row["name"],row["inputs"],row["outputs"],row["scalars"],row["index_lists"])
                counts[step]+=1
    assert [x["step"] for x in cap["steps"]]==list(range(scenario["steps"]))
    assert all(row["reference_checks"]["operator_sha256"]==shapes[i].hexdigest() and
               row["reference_checks"]["aten_calls"]==counts[i] for i,row in enumerate(cap["steps"]))
    for label,name in (("A","t0.json"),("B","B_rollout.json")):
        observed=read(SOURCE/name)
        proof=gate[label]
        compare_window(cap,observed,scenario["quality"])
        assert rollout_bytes(cap["steps"])==rollout_bytes(observed["steps"])
        assert proof["pass"] and proof["passed_all_local_gemm_checks"] and proof["passed_capture_control"]
        assert proof["compared_rollout_sha256"]==rollout_digest(observed["steps"])
        assert proof["candidate_rollout_sha256"]==sha(SOURCE/name)
        assert proof["captured_source_sha256"]==sha(SOURCE/"trace.json")
        assert proof["effective_config_hash"]==read(CONF/f"effective_{label}.json")["effective_config_hash"]
    assert gate["A"]["arithmetic_subtile_count"]==gate["B"]["arithmetic_subtile_count"]
    assert gate["A"]["gemm_comparisons"]==gate["B"]["gemm_comparisons"]
    assert gate["A"]["macro_block_count"]!=gate["B"]["macro_block_count"]
    write(SOURCE/"qualification.json",{"status":"passed","seed":scenario["seed"],
          "capture_raw_source_sha256":sha(SOURCE/"trace.json"),
          "paired_evidence_sha256":sha(SOURCE/"equivalence.json"),
          "exact_actions":len(cap["steps"]),"three_way_bitwise":True,"observed_paths":cap["reason_counts"],
          "verified_ATen_events":sum(counts.values()),"heldout_trace":True})

def builder(path,scenario):
    src=path.read_text()
    def sub(old,new):
        nonlocal src
        assert src.count(old)==1,old
        src=src.replace(old,new)
    sub('RUN = Path(__file__).resolve().parents[1]',f'RUN = Path({str(RUN)!r})')
    sub('RAW = RUN / "raw/P2/td_capture"','RAW = RUN / "raw/P2/walker_119"')
    sub('fixed MuJoCo Walker XML/config and seed 106; physics state recorded',
        f'fixed MuJoCo Walker XML/config and seed {scenario["seed"]}; physics state recorded')
    sub('"development": [scenario["scene_id"]],\n                                    "final_test": []',
        '"development": [],\n                                    "final_test": [scenario["scene_id"]]')
    start=next(l for l in src.splitlines() if 'history_path =' in l)
    sub(start+"\n    historical = rows(history_path)[:len(steps)]\n","")
    sub('        "historical_compiled_reasons_prefix": dict(Counter(r["reason"] for r in historical)),\n','')
    sub('        "historical_reason_mismatches": [i for i, z in enumerate(zip(steps, historical)) if z[0]["reason"] != z[1]["reason"]],\n','')
    adapted=WORK/"build_new_walker_ir.py"
    with adapted.open("x") as f:
        f.write(src)
    spec=importlib.util.spec_from_file_location("heldout_lowering",adapted)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.build()
    return adapted

def main():
    verify(read(CONF/"NEW_WINDOW_INPUT_SEAL.json")["input_pins"])
    scenario=read(CONF/"TD_SCENARIO.json")
    qualify(scenario)
    path=P3/"model_snapshot/build_ir.py"
    adapted=builder(path,scenario)
    write(OUT/"NEW_WALKER_IR_SEAL.json",{"pins":pins([
        DEST/"logical_ir.json",SOURCE/"qualification.json",SOURCE/"equivalence.json",adapted]),
        "new_scene":scenario["scene_id"],"source_IR_builder_sha256":sha(path),"functional_pair":True,
        "gpu_timing_used_for_prediction":False})
    print("P2 qualified unchanged observations and actions, IR has no device timing input.",flush=True)

if __name__=="__main__":
    main()
