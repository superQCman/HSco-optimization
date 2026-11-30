#!/usr/bin/env python3
"""Summarize the paired pilot from real videos and directly observed WorldCache decisions."""

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs/bmk-l2-cosmos-worldcache"
OUTPUT = ROOT / "analysis/bmk-l2-cosmos-worldcache/pilot"


def load(method):
    run = RUNS / f"pilot-{method}"
    validation = json.loads((run / "pilot_validation.json").read_text())
    if not validation["passed"]:
        raise ValueError(f"The recorded {method} pilot did not pass output and trace validation")
    return [json.loads(line) for line in (run / "pilot_requests.jsonl").read_text().splitlines()]


def write_rows(path, samples):
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=samples[0].keys())
        writer.writeheader()
        writer.writerows(samples)


def main():
    baseline, worldcache = load("baseline"), load("worldcache")
    if len(baseline) != len(worldcache) or len(baseline) != 6:
        raise ValueError("Expected all six paired pilot scenes")
    rows, forwards = [], []
    paths_by_step = defaultdict(set)
    for i, (reference, trial) in enumerate(zip(baseline, worldcache)):
        identity = (reference["scene"], reference["seed"])
        if (trial["scene"], trial["seed"]) != identity:
            raise ValueError("Pilot samples use different scenes or seeds")
        scene, seed = identity
        eligible = [entry for entry in trial["worldcache_forwards"] if not entry["retention_phase"]]
        for entry in eligible:
            paths_by_step[(entry["scheduler_step"], entry["cfg_slot"])].add(entry["path"])
        forwards.extend({"scene": scene, "seed": seed, **entry} for entry in trial["worldcache_forwards"])
        reused = sum(entry["path"] == "feature_reuse" for entry in eligible)
        row = {"scene": scene, "seed": seed, "first_request_in_process": i == 0,
               "eligible_forward_calls": len(eligible), "reused_forward_calls": reused,
               "eligible_reuse_fraction": reused / len(eligible),
               "executed_blocks": sum(len(entry["executed_blocks_in_order"]) for entry in trial["worldcache_forwards"])}
        for metric in ("e2e_wall_ns", "denoise_wall_ns"):
            row[f"baseline_{metric}"] = reference[metric]
            row[f"worldcache_{metric}"] = trial[metric]
            row[f"relative_saved_{metric}"] = 1 - trial[metric] / reference[metric]
        rows.append(row)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_rows(OUTPUT / "paired_scene_effects.csv", rows)
    with (OUTPUT / "worldcache_actual_forwards.jsonl").open("w") as output:
        for row in forwards:
            output.write(json.dumps(row) + "\n")
    summary = {"source_kind": "measured_pai_bench_g_pilot", "scene_count": len(rows), "repetitions_per_method_and_scene": 1,
               "observed_worldcache_cfg_forwards": len(forwards),
               "fixed_scheduler_step_and_cfg_positions_with_both_routes": sum(len(paths) == 2 for paths in paths_by_step.values()),
               "eligible_forward_calls": sum(row["eligible_forward_calls"] for row in rows),
               "reused_forward_calls": sum(row["reused_forward_calls"] for row in rows),
               "median_paired_e2e_reduction_fraction": median(row["relative_saved_e2e_wall_ns"] for row in rows),
               "median_paired_denoise_reduction_fraction": median(row["relative_saved_denoise_wall_ns"] for row in rows),
               "output_structure_validated": True, "model_guardrails_passed": True,
               "formal_quality_status": "pending_scoring_resources",
               "timing_scope": "Pilot stage synchronization used for both methods. WorldCache records the actual branch after executed blocks. First request may include model compilation; all samples are retained."}
    (OUTPUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
