#!/usr/bin/env python3
"""Summarize independently timed ProSim GPU attention ranges for pilot scenes."""

import csv
import json
from statistics import median

from l1_analyze import ROOT, read_json, write_csv


BASE = ROOT / "analysis/bmk-l3-prosim"
RUN = ROOT / "runs/bmk-l3-prosim/pilot-gpu-stage/episodes"


def main():
    prior = read_json(BASE / "pilot-v1/summary.json")
    stage_manifest = read_json(RUN / "sample_manifest.json")
    groups_by_scene = {scene: group for group in ("low", "high")
                       for scene in prior["exploratory_edge_tertiles"][f"{group}_scenes"]}
    if {entry[0] for entry in stage_manifest["scenes"]} != groups_by_scene.keys():
        raise ValueError("The diagnostic did not revisit the selected low and high pilot scenes")
    observations = {row["scene_id"]: row for row in csv.DictReader((BASE / "pilot-v1/scene_metrics.csv").open())}
    rows = []
    for scene, _, _ in stage_manifest["scenes"]:
        group = groups_by_scene[scene]
        evidence = RUN / scene / "gpu_stage"
        timing = read_json(evidence / "h100_observations/episode.json")
        result = read_json(evidence / "result.json")
        sample = observations[scene]
        ranges = timing["attention_module_intervals"]
        if len(ranges) != int(sample["sparse_operator_invocations"]):
            raise ValueError(f"Unexpected profiler scope for {scene}")
        rows.append({"scene": scene, "edge_group": group, "profile_ranges": len(ranges),
                     "effective_edges": int(sample["effective_sparse_edge_instances"]),
                     "trajectory_matches_t0": result["same_as_t0_within_tolerance"],
                     "t0_rollout_ade_m": sample["rollout_ade_m"],
                     "gpu_stage_rollout_ade_m": result["official_pair_traj_metrics"]["rollout_ade"],
                     "attention_stream_intervals_ms": sum(span["elapsed_ms"] for span in ranges),
                     "t0_forward_ms": float(sample["forward_ms"]), "t0_service_ms": float(sample["service_ms"]),
                     "trace_forward_ms": timing["forward_complete_wall"] / 1e6,
                     "source": str(evidence.relative_to(ROOT))})
    for row in rows:
        row["attention_fraction_of_profiled_forward_wall"] = row["attention_stream_intervals_ms"] / row["trace_forward_ms"]
    write_csv(BASE / "pilot_gpu_attention_stage.csv", rows, rows[0].keys())
    groups = {}
    for group in ("low", "high"):
        values = [entry for entry in rows if entry["edge_group"] == group]
        groups[group] = {"scenes": len(values), "trajectory_matches": sum(row["trajectory_matches_t0"] for row in values),
                         **{field: median(row[field] for row in values)
                         for field in ("attention_stream_intervals_ms", "attention_fraction_of_profiled_forward_wall",
                                       "t0_forward_ms", "t0_service_ms", "trace_forward_ms")}}
    report = {"kind": "exploratory_gpu_stage_events_on_author_demonstration_scenes",
              "scope": "Same-device GPU stream intervals. Input strata from the pilot.",
              "independent_scenes": len(rows),
              "trajectory_mismatches": [row["scene"] for row in rows if not row["trajectory_matches_t0"]],
              "all_trajectories_match": all(row["trajectory_matches_t0"] for row in rows), "by_edge_group": groups,
              "interpretation": "Descriptive timings retain every scene, including the instrumentation comparison mismatch."}
    (BASE / "pilot_gpu_attention_stage.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
