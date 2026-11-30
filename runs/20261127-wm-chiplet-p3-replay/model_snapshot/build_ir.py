"""Validate captured storage versions and produce a platform-independent controller IR."""
from collections import Counter, defaultdict
import hashlib
import json
from math import prod
from pathlib import Path

from mapping import digest, gemm


RUN = Path(__file__).resolve().parents[1]
RAW = RUN / "raw/P2/td_capture"
OUT = RUN / "workloads/tdmpc2_adarep"


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def write(path, value, compact=False):
    with path.open("x") as stream:
        json.dump(value, stream, indent=None if compact else 2, allow_nan=False)
        stream.write("\n")


def checked_view(view, objects):
    if view["item_bytes"] <= 0 or len(view["shape"]) != len(view["stride"]):
        raise ValueError(f"invalid tensor view {view}")
    offset = view["storage_offset_elements"]
    if prod(view["shape"]):
        lower = upper = offset
        for size, stride in zip(view["shape"], view["stride"]):
            lower += min(0, (size - 1) * stride)
            upper += max(0, (size - 1) * stride)
        if lower < 0 or (upper + 1) * view["item_bytes"] > objects[view["object"]]["storage_bytes"]:
            raise ValueError(f"tensor view addresses outside its logical storage {view}")


def build():
    trace = read(RAW / "trace.json")
    paired = read(RAW / "paired.json")
    scenario = read(RUN / "configs/TD_SCENARIO.json")
    if not paired["pass"]:
        raise ValueError("capture changed functional reference")
    steps = trace["steps"]
    if len(steps) != scenario["steps"] or [step["step"] for step in steps] != list(range(len(steps))):
        raise ValueError("capture is not the frozen contiguous prefix")
    previous_plan = None
    previous_cursor = 0
    for i, step in enumerate(steps):
        if i and steps[i - 1]["next_observation"] != step["observation"]:
            raise ValueError("broken environment feedback")
        if step["plan_before"] != previous_plan or step["cursor_before"] != previous_cursor:
            raise ValueError("broken controller state feedback")
        replan = step["path"] == "replan"
        if step["plan_step"] != (i if replan else previous_plan):
            raise ValueError("unexpected plan generation")
        if step["cursor_after"] != (1 if replan else previous_cursor + 1):
            raise ValueError("unexpected plan cursor")
        previous_plan, previous_cursor = step["plan_step"], step["cursor_after"]

    nodes = rows(RAW / "aten_calls.jsonl")
    calls = rows(RAW / "model_calls.jsonl")
    objects = read(RAW / "objects.json")
    static = [o["object_id"] for o in objects if o["origin"] in {"checkpoint", "controller_init"}]
    versions = dict.fromkeys(static, 0)
    producers = dict.fromkeys((obj, 0) for obj in static)
    retired = set()
    steps_summary = [{"logical_step": i, "path": step["path"], "reason": step["reason"],
                      "visibility_event": step["visibility_event"], "model_calls": Counter(),
                      "operators": Counter(), "gemm_macs": 0, "recorded_index_lists": 0,
                      "omitted_index_lists": 0, "gemm_shapes": set()} for i, step in enumerate(steps)]
    for call in calls:
        first, last = call["first_event"], call["past_last_event"]
        if first >= last or any(row["logical_step"] != call["logical_step"] for row in nodes[first:last]):
            raise ValueError(f"bad model call reference {call}")
        steps_summary[call["logical_step"]]["model_calls"][call["method"]] += 1
    templates = {}
    tasks = defaultdict(list)
    implicit = 0
    for index, row in enumerate(nodes):
        if row["event_id"] != index:
            raise ValueError("gapped source event IDs")
        if index and row["logical_step"] < nodes[index - 1]["logical_step"]:
            raise ValueError("source step order changed")
        name, step = row["name"], row["logical_step"]
        row["trajectory_id"] = scenario["scene_id"]
        row["task_id"] = f"{step}/{row['stage']}"
        row["op_id"] = str(index)
        row["template_id"] = name
        row["reference_event_ids"] = [index]
        tasks[row["task_id"]].append(index)
        templates.setdefault(name, {"operation": name, "source": "dispatcher" if name.startswith("aten.") else "controller"})
        ds = {index - 1} if index else set()
        if name == "observation_ready":
            view = row["output"]
            checked_view(view, objects)
            obj = view["object"]
            if obj in versions or objects[obj]["origin"] != "observation":
                raise ValueError("observation lacks external production")
            versions[obj] = 0
            producers[obj, 0] = index
        if name == "retire_storage":
            for obj in row["free"]:
                if obj in retired or obj not in versions:
                    raise ValueError(f"double or premature retirement {obj}")
                retired.add(obj)
                del versions[obj]
        inputs = row.get("inputs", [row["input"]] if "input" in row else [])
        roots = []
        for view in inputs:
            checked_view(view, objects)
            obj, ver = view["object"], view["version"]
            if obj in retired:
                raise ValueError(f"read of released storage {obj} at {index}")
            if obj not in versions:
                source = objects[obj]
                if not (source["origin"] == "implicit_input" and name == "aten.lift_fresh.default"
                        and source["storage_bytes"] == 4 and not view["shape"] and ver == 0):
                    raise ValueError(f"unresolved runtime input at {index}: {source}")
                roots.append(obj)
                implicit += 1
                versions[obj] = 0
                producers[obj, 0] = index
            if ver != versions[obj]:
                raise ValueError(f"stale data version {obj}:{ver} at {index}")
            p = producers[obj, ver]
            if p is not None and p != index:
                ds.add(p)
        for obj in row.get("produced", []):
            ver = versions[obj] + 1 if obj in versions else 0
            if obj in retired:
                raise ValueError(f"write to retired data {obj}")
            if obj not in versions and objects[obj]["first_event"] != index:
                raise ValueError(f"inconsistent birth event {obj}")
            versions[obj] = ver
            producers[obj, ver] = index
        for view in row.get("outputs", []):
            checked_view(view, objects)
            if versions.get(view["object"]) != view["version"]:
                raise ValueError(f"output has wrong object version {view}")
        row["dependencies"] = sorted(ds)
        row["scalar_literals"] = roots
        branch = steps[step]
        row["visibility_event"] = branch["visibility_event"] if row["stage"] in {"plan", "predict_plan", "action"} else None
        if row["visibility_event"] is not None and row["visibility_event"] >= index:
            raise ValueError("branch body precedes monitor decision")
        if name.startswith("aten."):
            summary = steps_summary[step]
            summary["operators"][name] += 1
            summary["recorded_index_lists"] += sum(a["values"] is not None for a in row["index_lists"])
            summary["omitted_index_lists"] += sum(a["values"] is None for a in row["index_lists"])
            spec = gemm(name, [(v["shape"], v["dtype"]) for v in inputs], row["scalars"])
            if spec is not None:
                row["logical_work"] = {"macs": spec.macs, "unit": "FP32 multiply-accumulate"}
                summary["gemm_macs"] += spec.macs
                summary["gemm_shapes"].add((spec.batch, spec.m, spec.n, spec.k))

    for step in steps:
        visible = nodes[step["visibility_event"]]
        assert visible["name"] == "branch_visible" and visible["logical_step"] == step["step"]
        assert bool(steps_summary[step["step"]]["model_calls"]["Q"]) == (step["path"] == "replan")
    for summary in steps_summary:
        summary["gemm_shapes"] = sorted(summary["gemm_shapes"])
    object_hash = digest(objects)
    trace_hash = digest({"steps": steps, "initial_state": trace["initial_state"],
                         "nodes": nodes, "objects": objects, "scenario": scenario})
    OUT.mkdir(parents=True, exist_ok=False)
    provenance = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                  [RAW / n for n in ("t0.json", "trace.json", "aten_calls.jsonl", "objects.json", "model_calls.jsonl", "paired.json", "B_rollout.json", "equivalence.json", "qualification.json")]}
    metadata = {
        "sample_type": "real_closed_loop", "workload_id": scenario["workload_id"],
        "scene_id": scenario["scene_id"], "trajectory_sha256": trace_hash,
        "state_sha256": digest(trace["initial_state"]), "objects_sha256": object_hash,
        "reference_config": read(RAW / "reference_config.json"), "raw_sha256": provenance,
        "scenario": scenario, "windows_overlap": False, "split": scenario["split"],
    }
    write(OUT / "manifest.yaml", metadata)
    write(OUT / "state_manifest.json", {"initial_state": trace["initial_state"],
          "state_sha256": metadata["state_sha256"], "warmup_steps": 0,
          "target_initial_locations": {"srams": "empty", "dram": "checkpoint and initialized planner mean"},
          "environment_reconstruction": "fixed MuJoCo Walker XML/config and seed 106; physics state recorded"})
    with (OUT / "semantic_trace.jsonl").open("x") as stream:
        for step in steps:
            stream.write(json.dumps(step, allow_nan=False, separators=(",", ":")) + "\n")
    write(OUT / "logical_ir.json", {
        "schema_version": "1.0", "metadata": metadata, "templates": templates,
        "semantics": [{"step": step["step"], "path": step["path"], "reason": step["reason"],
                       "visibility_event": step["visibility_event"], "plan_step": step["plan_step"]} for step in steps],
        "tasks": dict(tasks), "model_calls": calls, "objects": objects, "nodes": nodes,
    }, compact=True)
    write(OUT / "TRACE_SPLITS.json", {"calibration": [], "development": [scenario["scene_id"]],
                                    "final_test": [], "sample_group": "full scene and seed"})
    history_path = RUN.parents[1] / "wm_h100_phase0/runs/bmk-l1-tdmpc2-adarep/formal-light-walker-walk/episodes/walker-walk-106-adarep-0/logical_ir/decisions.jsonl"
    historical = rows(history_path)[:len(steps)]
    report = {
        "trace_sha256": trace_hash, "steps": len(steps), "observed_paths": trace["reason_counts"],
        "per_step": steps_summary, "operator_events": paired["operator_events"],
        "aten_operator_count": sum(sum(step["operators"].values()) for step in steps_summary),
        "logical_storage_objects": len(objects), "static_objects": len(static),
        "verified_scalar_materializations": implicit,
        "captured_model_calls": paired["model_calls"],
        "missing_control_steps": scenario["steps"] - len(steps),
        "missing_index_arrays_above_1024_elements": sum(s["omitted_index_lists"] for s in steps_summary),
        "historical_compiled_reasons_prefix": dict(Counter(r["reason"] for r in historical)),
        "historical_reason_mismatches": [i for i, z in enumerate(zip(steps, historical)) if z[0]["reason"] != z[1]["reason"]],
        "source_only_wall_s": paired["source_only_wall_s"], "partial_return": trace["partial_return"],
        "official_normalized_return": None,
    }
    write(OUT / "trace_audit.json", report)
    print(json.dumps({k: v for k, v in report.items() if k != "per_step"}))


if __name__ == "__main__":
    build()
