#!/usr/bin/env python3
"""Freeze the independent TD-MPC2 measurement and holdout design after the pilots."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASKS = ("walker-walk", "cheetah-run", "finger-spin")
PILOT = ROOT / "analysis/bmk-l1-tdmpc2-adarep/pilot-adjusted/summary.json"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    pilot = json.loads(PILOT.read_text())
    if pilot["attempts"] != 18 or pilot["failed_attempts"] or set(pilot["natural_dynamicity"]) != set(TASKS):
        raise ValueError("Expected all three planned independent pilot pairs")
    seeds = tuple(range(101, 111))
    split = {task: {} for task in TASKS}
    counter_candidates = {}
    for task in TASKS:
        order = sorted(seeds, key=lambda seed: hashlib.sha256(f"wm-phase0-v1:{task}:{seed}".encode()).digest())
        labels = ["train"] * 6 + ["validation"] * 2 + ["test"] * 2
        split[task] = {str(seed): label for seed, label in zip(order, labels)}
        counter_candidates[task] = order[:2]
    freeze = {
        "schema_version": "1.0", "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "specification_sha256": sha(ROOT / "specification/QUALIFICATION_PROTOCOL.md"),
        "benchmark_status": {"BMK-L2": "not_frozen_asset_access_required", "BMK-L3": "not_frozen_demo_coverage_only"},
        "BMK-L1": {
            "status": "frozen", "pilot_summary": str(PILOT.relative_to(ROOT)), "pilot_summary_sha256": sha(PILOT),
            "tasks": TASKS, "seeds": seeds, "holdout_by_task_seed": split,
            "measurement": {"device": "GPU-efc78b27-676b-cac1-8664-2244f5fddc5c", "compile": True,
                            "full_episode_steps": 500, "threads": 1, "untimed_planner_prewarming": True,
                            "complete_episode_warmups_per_method": 2, "t0_repetitions": 3,
                            "light_repetitions": 1, "methods": ["baseline", "fixed", "adarep"],
                            "runtime": "pytorch-2.7.1-cu128 + isolated compiler layer",
                            "primary_scope": "environment reset to full episode completion including CUDA completion",
                            "timing_diagnostics": "Save newly compiled graphs and all interruptions. Annotate and replay matched contaminated attempts."},
            "controller": {"horizon": 3, "interval": 2, "epsilon0": 0.35, "alpha_delta": 0.2,
                           "alpha_l": 0.2, "gamma": 0.1, "window": 10},
            "quality": {"normalization": "episode_return/1000", "max_absolute_mean_drop_by_task": 0.05,
                        "keep_all_failures": True, "requires_full_episode": True},
            "dynamicity": {"eligible_reasons": ["reuse_suffix", "deviation_exceeded"],
                           "minimum_each_path_fraction": 0.10, "minimum_each_path_independent_episodes": 3,
                           "ratio_alternative_p90_p10": 1.5,
                           "same_step_comparison": "within task, same cursor and exact logical step across seeds",
                           "matched_time_comparison": "mean over eligible cursor/50-step bins within each episode"},
            "effect": {"time_minimum": 0.10, "work_or_hbm_minimum": 0.20,
                       "ci_level": 0.95, "bootstrap_replicates": 10000, "bootstrap_seed": 40109,
                       "cluster": "task and initial seed; median over repeats, equal weight by task",
                       "baseline_comparison": "secondary, paired by task and seed"},
            "hardware": {"resource_intervention_after_g1_g2": True, "g3_absolute_delta_minimum": 0.10,
                         "g4_regret_minimum": 0.05},
            "deep_profile": {"seed_candidates_by_task": counter_candidates, "counter_repetitions": 2,
                             "representativeness": "two hash-selected independent training seeds per task",
                             "natural_point_selection": "chronologically first 50-step window/cursor with both routes, use first occurrence of each route",
                             "counter_scope": "one controller action interval, DRAM read+write via app-range replay",
                             "stage_gpu_busy_target_coverage": 0.8},
        },
    }
    path = ROOT / "protocol_frozen.json"
    with path.open("x") as stream:
        stream.write(json.dumps(freeze, indent=2) + "\n")
    print(f"Frozen L1 protocol SHA256 {sha(path)}")


if __name__ == "__main__":
    main()
