#!/usr/bin/env python3
"""Check isolated resource calibration and estimate matched path sensitivity."""

import argparse
import json
import random
from collections import defaultdict
from statistics import mean, median

from l1_analyze import ROOT, RUNS, percentile, read_json, read_jsonl, write_csv
from l1_g3_run import DESIGN, FORMAL, FROZEN, TASK


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def verify_cpu(before, after, design, treatment):
    limited = treatment == "limited"
    target = design["docker_limited_quota_us"] if limited else -1
    for state in before, after:
        if state["affinity"] != design["fixed_affinity"] or state["quota_us"] != target:
            raise ValueError(f"CPU affinity or quota did not match {treatment}")
        if limited and state["period_us"] != design["docker_cpu_period_us"]:
            raise ValueError("The intervention period did not match the frozen design")
    changes = {key: after["stats"][key] - before["stats"][key] for key in before["stats"]}
    if limited and changes["nr_throttled"] <= 0:
        raise ValueError("The limit did not constrain CPU execution")
    return changes


def calibration(design):
    rows = []
    rates = defaultdict(list)
    fingerprints = set()
    for item in design["calibration_order"]:
        path = RUNS / item["label"] / "calibration.json"
        record = read_json(path)
        treatment = item["treatment"]
        cpu = record["cpu"]
        changes = verify_cpu(cpu["before"], cpu["after"], design, treatment)
        for repeat, sample in enumerate(cpu["samples"]):
            fingerprints.add(sample["result"])
            rate = sample["work_iterations"] * 1e9 / sample["wall_ns"]
            rates[(treatment, "cpu")].append(rate)
            rows.append({"treatment": treatment, "axis": "cpu", "repeat": repeat, "units_per_second": rate,
                         "thread_cpu_ns": sample["thread_cpu_ns"], "unit": "hash iterations/s",
                         "throttled_periods_in_run": changes["nr_throttled"], "evidence": str(path.relative_to(ROOT))})
        for axis in ("gemm", "triad"):
            data = record[axis]
            for repeat, elapsed in enumerate(data["cuda_event_ms"]):
                rate = data["work_per_iteration"] * 1000 / elapsed
                rates[(treatment, axis)].append(rate)
                rows.append({"treatment": treatment, "axis": axis, "repeat": repeat, "units_per_second": rate,
                             "thread_cpu_ns": None, "unit": f"{data['work_unit']}/s",
                             "throttled_periods_in_run": changes["nr_throttled"], "evidence": str(path.relative_to(ROOT))})
    if len(fingerprints) != 1:
        raise ValueError("CPU calibration calculations differed across treatments")
    change = {axis: median(rates[("limited", axis)]) / median(rates[("base", axis)]) - 1
              for axis in ("cpu", "gemm", "triad")}
    verified = (change["cpu"] <= -design["target_service_reduction_minimum"] and
                all(abs(change[axis]) <= design["other_axis_change_maximum"] for axis in ("gemm", "triad")))
    summary = {"target_axis_verified": verified, "limited_over_base_minus_one": change,
               "independent_container_starts_by_treatment": 2, "measurements_per_container_and_axis": 3,
               "source_kind": "measured_h100_and_dedicated_task_cpu_quota",
               "matched_cpu_affinity": design["fixed_affinity"]}
    write_csv(FORMAL / "g3_calibration.csv", rows, rows[0].keys())
    write_json(FORMAL / "g3_calibration_summary.json", summary)
    return summary


def sample_metrics(directory, seed, repeat, treatment, throttled):
    reference = RUNS / f"formal-light-{TASK}" / "episodes" / f"{TASK}-{seed}-adarep-0"
    signature = read_json(directory / "logical_ir/manifest.json")["logical_signature"]
    original_signature = read_json(reference / "logical_ir/manifest.json")["logical_signature"]
    outcome = read_json(directory / "result.json")
    original_outcome = read_json(reference / "result.json")
    for key in "action_sha256", "reward_sha256", "reason_counts", "normalized_return", "steps":
        if outcome[key] != original_outcome[key]:
            raise ValueError(f"Matched output mismatch for {directory}: {key}")
    if signature != original_signature or outcome["new_compile_graphs"] != 0:
        raise ValueError(f"Different logic or unexpected compilation in {directory}")
    decisions = read_jsonl(directory / "logical_ir/decisions.jsonl")
    measured = read_json(directory / "h100_observations/episode.json")
    windows = defaultdict(lambda: defaultdict(list))
    for event in decisions:
        if event["trigger"] in ("reuse_suffix", "deviation_exceeded"):
            step = int(event["decision_id"].rsplit(":", 1)[1])
            window = windows[(step // 50, event["cursor_before"])][event["selected_path"]]
            observation = measured["steps"][step]
            if observation["step"] != step:
                raise ValueError("Action timing chronology is incomplete")
            window.append(observation)
    matched = [pairs for pairs in windows.values() if len(pairs) == 2]
    if not matched:
        raise ValueError(f"No matched natural branches in {directory}")
    row = {"treatment": treatment, "seed": seed, "repeat": repeat, "windows": len(matched),
           "service_e2e_ns": measured["service_e2e"], "all_actions_rewards_and_paths_match": True,
           "container_throttled_periods": throttled, "evidence": str(directory.relative_to(ROOT))}
    for role in "replan", "reuse":
        row[f"{role}_steps"] = sum(len(pairs[role]) for pairs in matched)
        for field in "action_ns", "env_and_validation_ns":
            row[f"{role}_{field}"] = mean(median(obs[field] for obs in pairs[role]) for pairs in matched)
    return row


def sensitivity(design, cal):
    if not cal["target_axis_verified"]:
        raise ValueError("Treatment is not an isolated CPU capacity change")
    episodes = []
    per_sample = defaultdict(list)
    for batch in design["batches"]:
        group = RUNS / batch["label"] / "episodes"
        treatment = batch["treatment"]
        cpu = read_json(group / "cpu_intervention.json")
        changes = verify_cpu(cpu["before"], cpu["after"], design, treatment)
        for seed in batch["seeds"]:
            for repeat in range(design["repetitions_per_seed_and_treatment"]):
                episode = group / f"{TASK}-{seed}-adarep-{repeat}"
                row = sample_metrics(episode, seed, repeat, treatment, changes["nr_throttled"])
                episodes.append(row)
                per_sample[(seed, treatment)].append(row)
    seeds = sorted({seed for seed, _ in per_sample})
    endpoints = ("replan_action_ns", "reuse_action_ns", "service_e2e_ns", "replan_env_and_validation_ns", "reuse_env_and_validation_ns")
    samples = []
    for seed in seeds:
        entry = {"seed": seed}
        for endpoint in endpoints:
            base = median(row[endpoint] for row in per_sample[(seed, "base")])
            limited = median(row[endpoint] for row in per_sample[(seed, "limited")])
            entry[endpoint] = limited / base - 1
        samples.append(entry)
    protocol = read_json(FROZEN)["BMK-L1"]["effect"]
    rng = random.Random(protocol["bootstrap_seed"])

    def estimates(rows):
        ans = {field: median(row[field] for row in rows) for field in endpoints}
        ans["delta_replan_minus_reuse"] = ans["replan_action_ns"] - ans["reuse_action_ns"]
        return ans

    points = estimates(samples)
    bootstrap = [estimates(rng.choices(samples, k=len(samples))) for _ in range(protocol["bootstrap_replicates"])]
    effect = {name: {"estimate": value, "ci_95": [percentile([row[name] for row in bootstrap], p) for p in (0.025, 0.975)]}
              for name, value in points.items()}
    primary = effect["delta_replan_minus_reuse"]
    threshold = design["minimum_absolute_sensitivity_delta"]
    low, high = primary["ci_95"]
    if abs(primary["estimate"]) >= threshold and (low > 0 or high < 0):
        status = "pass"
    elif low > -threshold and high < threshold:
        status = "fail"
    else:
        status = "inconclusive"
    summary = {"status": status, "source_kind": "measured_cpu_quota_intervention_on_h100_host",
               "intervention_axis": "effective per-container CPU service including scheduler throttling",
               "non_cpu_service_calibration": cal["limited_over_base_minus_one"], "effect_fraction": effect,
               "all_actions_rewards_and_paths_match": True, "independent_seeds": seeds,
               "complete_episode_count": len(episodes), "per_seed_slowdown_fraction": samples}
    write_csv(FORMAL / "g3_intervention.csv", episodes, episodes[0].keys())
    table = [{"metric": key, "slowdown_fraction": value["estimate"], "ci95_low": value["ci_95"][0],
              "ci95_high": value["ci_95"][1], "independent_seeds": len(seeds)} for key, value in effect.items()]
    write_csv(FORMAL / "g3_sensitivity.csv", table, table[0].keys())
    write_json(FORMAL / "g3_summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("calibration", "sensitivity"))
    args = parser.parse_args()
    design = read_json(DESIGN)
    if args.mode == "calibration":
        out = calibration(design)
    else:
        out = sensitivity(design, read_json(FORMAL / "g3_calibration_summary.json"))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
