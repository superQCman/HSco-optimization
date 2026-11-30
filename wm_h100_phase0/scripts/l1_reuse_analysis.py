#!/usr/bin/env python3
"""Compare the separately collected L1 action-reuse ablation at common seeds."""

import json
from statistics import mean

from l1_analyze import ROOT, RUNS, read_json, write_csv


OUT = ROOT / "analysis/bmk-l1-tdmpc2-adarep"


def main():
    tasks = ("cheetah-run", "finger-spin")
    seeds = (211, 223, 227)
    comparisons = []
    for task in tasks:
        for seed in seeds:
            group = {}
            for scenario in ("frozen", "near-zero"):
                run = f"diagnostic-reuse-{task}-{scenario}"
                for method in ("baseline", "adarep"):
                    folder = RUNS / run / "episodes" / f"{task}-{seed}-{method}-0"
                    result = read_json(folder / "result.json")
                    timing = read_json(folder / "h100_observations/episode.json")
                    if not result["valid_action_and_horizon"] or result["steps"] != 500:
                        raise ValueError(f"Invalid diagnostic episode: {folder}")
                    group[scenario, method] = result
                    comparisons.append({"task": task, "seed": seed, "scenario": scenario, "method": method,
                                        "normalized_return": result["normalized_return"], "replans": result["replans"],
                                        "reuses": result["reuses"], "service_ms": timing["service_e2e"] / 1e6,
                                        "action_sha256": result["action_sha256"], "source": str(folder.relative_to(ROOT))})
            if group["frozen", "baseline"]["action_sha256"] != group["near-zero", "baseline"]["action_sha256"]:
                raise ValueError(f"The paired reference drifted in {task}/{seed}")
    write_csv(OUT / "action_reuse_diagnostic.csv", comparisons, comparisons[0].keys())
    report = {"scope": "Controlled diagnostic. Seeds are disjoint from pilot and formal qualification.",
              "epsilon_frozen": 0.35, "epsilon_near_zero": 1e-12, "independent_seeds_per_task": list(seeds),
              "by_task": {}}
    for task in tasks:
        values = [row for row in comparisons if row["task"] == task]
        regimes = {}
        for setting in ("frozen", "near-zero"):
            baseline = {row["seed"]: row for row in values if row["scenario"] == setting and row["method"] == "baseline"}
            adaptive = [row for row in values if row["scenario"] == setting and row["method"] == "adarep"]
            regimes[setting] = {
                "mean_normalized_return_change": mean(row["normalized_return"] - baseline[row["seed"]]["normalized_return"]
                                                     for row in adaptive),
                "paired_mean_service_time_reduction": mean(1 - row["service_ms"] / baseline[row["seed"]]["service_ms"]
                                                           for row in adaptive),
                "reuse_steps": sum(row["reuses"] for row in adaptive),
                "identical_action_trajectories_to_baseline": sum(row["action_sha256"] == baseline[row["seed"]]["action_sha256"]
                                                                 for row in adaptive),
            }
        report["by_task"][task] = regimes
    (OUT / "action_reuse_diagnostic.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
