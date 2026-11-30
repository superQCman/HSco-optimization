#!/usr/bin/env python3
"""Summarize independent ProSim demo scenes without pooling repeated time steps."""

import argparse
import hashlib
import json
from collections import Counter
from statistics import median
from pathlib import Path

from l1_analyze import percentile, read_json, read_jsonl, write_csv


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "analysis/bmk-l3-prosim"


def logical_projection(trace, rows):
    signature_source = [(item["logical_step"], item["operator"], item["dtype"], item["source_shape"],
                         item["destination_shape"], item["edge_index_sha256"]) for item in rows]
    signature = hashlib.sha256(json.dumps(signature_source, separators=(",", ":")).encode()).hexdigest()
    checks = {
        "nonempty_sparse_attention_trace": bool(rows),
        "actual_edge_shape_matches_observed_count": all(item["edge_index_shape"] == [2, item["edge_count"]] for item in rows),
        "all_edge_tensors_have_ordered_index_sha256": all(len(item["edge_index_sha256"]) == 64 for item in rows),
        "operator_counts_have_no_physical_counters": all(not any(k.endswith("_ns") for k in item) for item in rows),
        "setup_and_eight_closed_loop_planning_ticks_present": sorted({item["logical_step"] for item in rows})
        == [-1, 0, 10, 20, 30, 40, 50, 60, 70],
    }
    manifest = read_json(trace / "manifest.json")
    manifest["logical_signature"] = signature
    manifest["full_dataflow_graph_available"] = False
    manifest["op_scope"] = "Actual sparse AttentionLayer invocations; graph construction and inter-op tensor identity remain opaque"
    (trace / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    with (trace / "operators.jsonl").open("w") as output:
        for index, entry in enumerate(rows):
            record = {"op_id": f"attention:{index}", "task_id": "closed_loop_scene_rollout", "op_type": "sparse_attention",
                      "template_id": entry["operator"], "logical_step": entry["logical_step"],
                      "shape_in": [entry["source_shape"], entry["destination_shape"], entry["relation_shape"],
                                   entry["edge_index_shape"]], "dtype": entry["dtype"],
                      "logical_flops": None, "logical_read_bytes": None, "logical_write_bytes": None,
                      "attention_dot_and_weighted_reduction_flops": entry.get("attention_inner_flops"),
                      "input_edge_index_bytes": entry.get("index_bytes"),
                      "access_descriptor": {"effective_edges": entry["edge_count"],
                                            "destination_degree_max": entry["destination_degree_max"],
                                            "ordered_index_sha256": entry["edge_index_sha256"]},
                      "unknown_reason": "Full projection, relation, softmax, scatter and app-level memory model are not covered"}
            output.write(json.dumps(record) + "\n")
    (trace / "ir_validation.json").write_text(json.dumps({"logical_signature": signature, "checks": checks,
                                                          "complete_software_dag": False}, indent=2) + "\n")
    if not all(checks.values()):
        raise ValueError(f"Invalid sparse attention trace {trace}")
    return signature


def scene_row(directory, expected_repeats):
    light = read_json(directory / "light/result.json")
    timing = [read_json(path) for path in sorted(directory.glob("t0*/h100_observations/episode.json"))]
    t0 = [read_json(path) for path in sorted(directory.glob("t0*/result.json"))]
    if len(t0) != expected_repeats or len(timing) != expected_repeats:
        raise ValueError(f"Missing T0 observation in {directory}")
    trace = directory / "light/logical_ir"
    rows = read_jsonl(trace / "attention.jsonl")
    signature = logical_projection(trace, rows)
    template = [(item["logical_step"], item["operator"]) for item in rows]
    template_hash = hashlib.sha256(json.dumps(template, separators=(",", ":")).encode()).hexdigest()
    median_ms = {key: median(row[key] for row in timing) / 1e6 for key in
                 ("data_preprocess", "host_to_device_wall", "forward_complete_wall", "warm_service_to_forward_end")}
    light_compare = light["repeat_comparison"]
    quality = t0[0]["official_pair_traj_metrics"]
    return {"scene_id": light["scene_id"], "seed": light["seed"], "independent_t0_repeats": expected_repeats,
            "target_agents": light["agent_count"], "closed_loop_steps": light["closed_loop_steps"],
            "sparse_operator_invocations": len(rows), "attention_template_sha256": template_hash,
            "effective_sparse_edge_instances": sum(item["edge_count"] for item in rows),
            "logical_edge_index_bytes": sum(item["index_bytes"] for item in rows) if "index_bytes" in rows[0] else None,
            "logical_attention_inner_flops": sum(item["attention_inner_flops"] for item in rows)
            if "attention_inner_flops" in rows[0] else None,
            "rollout_ade_m": quality["rollout_ade"], "ade_m": quality["ade"], "fde_m": quality["fde"],
            "all_trajectories_valid": all(item["trajectory_valid"] for item in [*t0, light]),
            "light_output_allclose": light_compare["allclose"], "trace_max_absolute_difference": light_compare["max_absolute_difference"],
            "preprocess_ms": median_ms["data_preprocess"], "transfer_ms": median_ms["host_to_device_wall"],
            "forward_ms": median_ms["forward_complete_wall"], "service_ms": median_ms["warm_service_to_forward_end"],
            "logical_signature": signature, "evidence": str(directory.relative_to(ROOT))}


def distribution(values):
    p10, p50, p90 = (percentile(values, value) for value in (0.1, 0.5, 0.9))
    return {"min": min(values), "p10": p10, "median": p50, "p90": p90, "max": max(values),
            "p90_p10": p90 / p10 if p10 else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, choices=("smoke-v2", "pilot-v1", "pilot-gpu-stage", "pilot-deterministic-v1",
                                                        "diagnostic-repeat-scene3", "diagnostic-deterministic-scene3"))
    args = parser.parse_args()
    episodes = ROOT / "runs/bmk-l3-prosim" / args.run / "episodes"
    manifest = read_json(episodes / "sample_manifest.json")
    samples, failures = [], []
    for name, _, _ in manifest["scenes"]:
        directory = episodes / name
        failure = directory / "failure.json"
        if failure.is_file():
            failures.append(read_json(failure))
            continue
        samples.append(scene_row(directory, manifest.get("t0_repeats", 1)))
    if not samples:
        raise ValueError(f"No valid ProSim rollout in {args.run}")
    templates = Counter(item["attention_template_sha256"] for item in samples)
    columns = ("target_agents", "effective_sparse_edge_instances", "forward_ms", "preprocess_ms", "service_ms", "rollout_ade_m")
    summary = {"run": args.run, "independent_scenes": len(samples), "failures": failures,
               "valid_trajectories": sum(item["all_trajectories_valid"] for item in samples),
               "light_repeats_allclose": sum(item["light_output_allclose"] for item in samples),
               "max_light_trajectory_error": max(item["trace_max_absolute_difference"] for item in samples),
               "template_signature_counts": dict(templates),
               "distributions": {key: distribution([item[key] for item in samples]) for key in columns},
               "coverage": "Author waymo_train demo subset, separate from a licensed independent benchmark validation set"}
    if len(samples) >= 12:
        ordered = sorted(samples, key=lambda item: item["effective_sparse_edge_instances"])
        low, high = ordered[:4], ordered[-4:]
        summary["exploratory_edge_tertiles"] = {
            "low_scenes": [item["scene_id"] for item in low], "high_scenes": [item["scene_id"] for item in high],
            **{key: {"low_median": median(item[key] for item in low), "high_median": median(item[key] for item in high)}
               for key in ("effective_sparse_edge_instances", "preprocess_ms", "forward_ms", "service_ms")},
        }
    destination = OUTPUT / args.run
    destination.mkdir(parents=True, exist_ok=True)
    write_csv(destination / "scene_metrics.csv", samples, samples[0].keys())
    (destination / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
