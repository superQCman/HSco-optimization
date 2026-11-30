#!/usr/bin/env python3
"""Reanalyze original Walker trajectories at matched workload and CPU supply."""

from collections import defaultdict
from itertools import combinations, groupby
import json
import math
import random
from statistics import mean, median, pstdev

from l1_analyze import ROOT, RUNS, percentile, read_json, read_jsonl, write_csv
from l1_g3_analyze import verify_cpu


TASK = "walker-walk"
FORMAL = ROOT / "analysis/bmk-l1-tdmpc2-adarep/formal"
OUT = FORMAL.parent / "release-supplement"
PHYSICAL = "h100_observations/episode.json"
VOLUME = ("logical_flops", "logical_read_bytes", "logical_write_bytes")
TIME_FIELDS = ("controller_ns", "environment_ns", "window_wall_ns")
IDENTITY = ("steps", "action_sha256", "reward_sha256", "reason_counts", "valid_action_and_horizon")


def dump(path, values):
    path.write_text(json.dumps(values, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def table(path, rows):
    if rows:
        write_csv(path, rows, rows[0].keys())


def interval(values, statistic=median):
    if not values:
        return {"n": 0, "estimate": None, "ci95": None, "exact_sign_p": None}
    rng = random.Random(40109)
    samples = [statistic(rng.choices(values, k=len(values))) for _ in range(10000)] if len(values) >= 3 else []
    nonzero = [x for x in values if x]
    positive = sum(x > 0 for x in nonzero)
    small = min(positive, len(nonzero) - positive)
    sign_p = min(1, 2 * sum(math.comb(len(nonzero), i) for i in range(small + 1)) / 2 ** len(nonzero)) if nonzero else 1
    return {"n": len(values), "estimate": statistic(values),
            "ci95": [percentile(samples, p) for p in (0.025, 0.975)] if samples else None,
            "exact_sign_p": sign_p, "min": min(values), "max": max(values)}


def load_episode(folder, reference=None):
    result = read_json(folder / "result.json")
    timing = read_json(folder / PHYSICAL)
    steps = timing["steps"]
    decisions = read_jsonl(folder / "logical_ir/decisions.jsonl")
    if (not result["valid_action_and_horizon"] or result["new_compile_graphs"] != 0
            or len(steps) != 500 or len(decisions) != 500
            or any(row["step"] != index for index, row in enumerate(steps))):
        raise ValueError(f"Incomplete or newly compiled capture: {folder}")
    if reference is not None:
        if any(result[key] != reference["result"][key] for key in IDENTITY):
            raise ValueError(f"Different trajectory in matched treatment: {folder}")
        signature = read_json(folder / "logical_ir/manifest.json")["logical_signature"]
        if signature != reference["signature"] or decisions != reference["decisions"]:
            raise ValueError(f"Different logical path in matched treatment: {folder}")
    return {"result": result, "timing": timing, "decisions": decisions, "folder": folder}


def clock_fields(steps):
    action = sum(row["action_ns"] for row in steps)
    env = sum(row["env_and_validation_ns"] for row in steps)
    span = steps[-1]["start_ns"] + steps[-1]["action_ns"] + steps[-1]["env_and_validation_ns"] - steps[0]["start_ns"]
    return {"controller_ns": action, "environment_ns": env, "window_wall_ns": span}


def natural_windows(frozen):
    references, rows, method_rows = {}, [], []
    light = RUNS / f"formal-light-{TASK}/episodes"
    t0 = RUNS / f"formal-t0-{TASK}/episodes"
    for seed in frozen["seeds"]:
        folder = light / f"{TASK}-{seed}-adarep-0"
        episode = load_episode(folder)
        episode["signature"] = read_json(folder / "logical_ir/manifest.json")["logical_signature"]
        references[seed] = episode
        decisions = episode["decisions"]
        steps = episode["timing"]["steps"]
        modeled = defaultdict(lambda: [0, 0, 0])
        for op in read_jsonl(folder / "logical_ir/operators.jsonl"):
            if op["logical_flops"] is None:
                continue
            bucket = modeled[int(op["op_id"].rsplit(":", 1)[1])]
            for col, key in enumerate(VOLUME):
                bucket[col] += op[key]
        for method in ("baseline", "fixed", "adarep"):
            siblings = sorted(t0.glob(f"{TASK}-{seed}-{method}-*"))
            if len(siblings) != 3:
                raise ValueError(f"Expected three original T0 runs for {seed} {method}")
            results = [read_json(path / "result.json") for path in siblings]
            reference = episode["result"] if method == "adarep" else results[0]
            if any(any(r[key] != reference[key] for key in IDENTITY) for r in results):
                raise ValueError(f"T0 trajectories do not agree for {seed} {method}")
            method_rows.append({"seed": seed, "method": method, "normalized_return": reference["normalized_return"],
                                "planner_calls": reference["replans"], "dynamics_calls": reference["dynamics_model_calls"],
                                "service_ns": median(read_json(path / PHYSICAL)["service_e2e"] for path in siblings)})
        for length in (50, 100):
            for start in range(0, 500, length):
                end = start + length
                flags = [row["selected_path"] == "replan" for row in decisions[start:end]]
                replans = [start + i for i, flag in enumerate(flags) if flag]
                gaps = [b - a for a, b in zip(replans, replans[1:])]
                time_gaps = [(steps[b]["start_ns"] - steps[a]["start_ns"]) / 1e6 for a, b in zip(replans, replans[1:])]
                rows.append({"seed": seed, "start": start, "length": length, "replan_count": len(replans),
                             "initial_cursor": decisions[start]["cursor_before"],
                             "adjacent_replan_pairs": sum(a and b for a, b in zip(flags, flags[1:])),
                             "max_replan_run": max((sum(1 for _ in run) for yes, run in groupby(flags) if yes), default=0),
                             "median_interarrival_steps": median(gaps), "interarrival_step_cv": pstdev(gaps) / mean(gaps),
                             "median_observed_interarrival_ms": median(time_gaps),
                             **{key: sum(modeled[i][col] for i in range(start, end)) for col, key in enumerate(VOLUME)},
                             **clock_fields(steps[start:end]), "gpu_busy_ns": None,
                             "planner_step_indices": json.dumps(replans), "source": str(folder.relative_to(ROOT))})
    return references, rows, method_rows


def release_matches(rows):
    pairs = []
    for kind, group_field in (("same_seed", "seed"), ("same_step_band", "start")):
        groups = defaultdict(list)
        for row in rows:
            key = tuple(row[field] for field in (group_field, "length", "replan_count", "initial_cursor", *VOLUME))
            groups[key].append(row)
        for group in groups.values():
            for a, b in combinations(group, 2):
                if a["adjacent_replan_pairs"] == b["adjacent_replan_pairs"]:
                    continue
                low, high = sorted((a, b), key=lambda row: row["adjacent_replan_pairs"])
                pairs.append({"match": kind, "length": low["length"], "low_seed": low["seed"], "high_seed": high["seed"],
                              "low_start": low["start"], "high_start": high["start"], "replan_count": low["replan_count"],
                              "initial_cursor": low["initial_cursor"], **{key: low[key] for key in VOLUME},
                              "adjacent_pair_delta": high["adjacent_replan_pairs"] - low["adjacent_replan_pairs"],
                              "low_max_burst": low["max_replan_run"], "high_max_burst": high["max_replan_run"],
                              **{f"high_vs_low_{field}": high[field] / low[field] - 1 for field in TIME_FIELDS}})
    summary, primary_seed_rows = {}, []
    for length in (50, 100):
        same_seed = [r for r in pairs if r["length"] == length and r["match"] == "same_seed" and r["adjacent_pair_delta"] >= 2]
        grouped = defaultdict(list)
        for row in same_seed:
            grouped[row["low_seed"]].append(row)
        seed_values = [{"seed": seed, "length": length, "pairs": len(group),
                        **{key: median(row[key] for row in group) for key in (f"high_vs_low_{f}" for f in TIME_FIELDS)}}
                       for seed, group in sorted(grouped.items())]
        primary_seed_rows.extend(seed_values)
        cross = [r for r in pairs if r["length"] == length and r["match"] == "same_step_band" and r["adjacent_pair_delta"] >= 2]
        # Independent cross-seed pairs are chosen only from schedules and seed IDs.
        ordered = sorted(cross, key=lambda p: (-p["adjacent_pair_delta"], p["low_start"], p["low_seed"], p["high_seed"]))
        chosen, used = [], set()
        for row in ordered:
            seeds = {row["low_seed"], row["high_seed"]}
            if not used & seeds:
                chosen.append(row)
                used.update(seeds)
        summary[str(length)] = {"windows": sum(r["length"] == length for r in rows), "strong_within_seed_pairs": len(same_seed),
                                "strong_same_band_pairs": len(cross), "independent_same_band_pairs": len(chosen),
                                "within_seed": {field: interval([r[f"high_vs_low_{field}"] for r in seed_values]) for field in TIME_FIELDS},
                                "same_band_descriptive": {field: interval([r[f"high_vs_low_{field}"] for r in chosen]) for field in TIME_FIELDS}}
    return pairs, primary_seed_rows, summary


def quota_windows(references, natural):
    design = read_json(FORMAL / "g3_design.json")
    calibration = read_json(FORMAL / "g3_calibration_summary.json")
    if not calibration["target_axis_verified"]:
        raise ValueError("Existing quota calibration is not verified")
    data, quota_stats = defaultdict(list), []
    for batch in design["batches"]:
        treatment = batch["treatment"]
        folder = RUNS / batch["label"] / "episodes"
        cgroup = read_json(folder / "cpu_intervention.json")
        change = verify_cpu(cgroup["before"], cgroup["after"], design, treatment)
        quota_stats.append({"treatment": treatment, "batch": batch["label"], **change})
        for seed in batch["seeds"]:
            for repeat in range(design["repetitions_per_seed_and_treatment"]):
                episode = load_episode(folder / f"{TASK}-{seed}-adarep-{repeat}", references[seed])
                data[seed, treatment].append(episode["timing"])
    windows, decomposition = [], []
    for row in natural:
        seed, start = row["seed"], row["start"]
        if (seed, "base") not in data or row["length"] != 50:
            continue
        replan = row["replan_count"]
        stratum = "low" if replan <= 18 else "middle" if replan <= 20 else "high"
        values = {treatment: [clock_fields(item["steps"][start:start + 50]) for item in data[seed, treatment]]
                  for treatment in ("base", "limited")}
        entry = {"seed": seed, "start": start, "replan_count": replan, "stratum": stratum}
        for field in TIME_FIELDS:
            for treatment in values:
                entry[f"{treatment}_{field}"] = median(row[field] for row in values[treatment])
            entry[f"slowdown_{field}"] = entry[f"limited_{field}"] / entry[f"base_{field}"] - 1
        windows.append(entry)
    groups = defaultdict(list)
    for row in windows:
        groups[row["seed"], row["stratum"]].append(row)
    seeds = sorted({row["seed"] for row in windows})
    changes = []
    for seed in seeds:
        values = {s: groups[seed, s] for s in ("low", "middle", "high")}
        if values["low"] and values["high"]:
            changes.append({"seed": seed, "low_windows": len(values["low"]), "high_windows": len(values["high"]),
                            **{f"delta_{field}": median(r[f"slowdown_{field}"] for r in values["high"]) -
                               median(r[f"slowdown_{field}"] for r in values["low"]) for field in TIME_FIELDS}})
        field_changes = {}
        for treatment in ("base", "limited"):
            rollouts = data[seed, treatment]
            measured = []
            for run in rollouts:
                fields = clock_fields(run["steps"])
                residual = run["service_e2e"] - fields["controller_ns"] - fields["environment_ns"]
                measured.append({"service_ns": run["service_e2e"], "other_ns": residual, **fields})
            field_changes[treatment] = {key: mean(r[key] for r in measured) for key in measured[0]}
        decomposition.append({"seed": seed, **{f"extra_{key}": field_changes["limited"][key] - field_changes["base"][key]
                                              for key in field_changes["base"]}})
    summary = {"windows": len(windows), "independent_seeds": len(seeds), "matched_full_episodes": sum(map(len, data.values())),
               "high_minus_low": {field: interval([row[f"delta_{field}"] for row in changes]) for field in TIME_FIELDS},
               "by_stratum": {s: {"windows": sum(r["stratum"] == s for r in windows),
                                  **{field: interval([median(r[f"slowdown_{field}"] for r in groups[seed, s])
                                                     for seed in seeds if groups[seed, s]]) for field in TIME_FIELDS}}
                              for s in ("low", "middle", "high")},
               "mean_added_episode_ns": {key: mean(r[key] for r in decomposition) for key in decomposition[0] if key != "seed"},
               "cgroup_batches": quota_stats}
    return windows, changes, decomposition, summary


def method_comparison(method_rows):
    by_seed = defaultdict(dict)
    for row in method_rows:
        by_seed[row["seed"]][row["method"]] = row
    pairs = [(r["adarep"], r["fixed"]) for r in by_seed.values()]
    return {"adarep_vs_fixed_service_reduction": interval([1 - a["service_ns"] / f["service_ns"] for a, f in pairs], mean),
            "adarep_minus_fixed_normalized_return": interval([a["normalized_return"] - f["normalized_return"] for a, f in pairs], mean),
            "adarep_vs_fixed_planner_call_reduction": interval([1 - a["planner_calls"] / f["planner_calls"] for a, f in pairs], mean),
            "adarep_vs_fixed_dynamics_call_reduction": interval([1 - a["dynamics_calls"] / f["dynamics_calls"] for a, f in pairs], mean)}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    frozen = read_json(ROOT / "protocol_frozen.json")["BMK-L1"]
    references, natural, methods = natural_windows(frozen)
    matches, release_seeds, release = release_matches(natural)
    quota, contrasts, decomposition, sensitivity = quota_windows(references, natural)
    for name, rows in (("natural_windows", natural), ("equal_work_pairs", matches), ("equal_work_seed_effects", release_seeds),
                       ("quota_windows", quota), ("quota_seed_contrasts", contrasts), ("quota_time_decomposition", decomposition),
                       ("fixed_interval_reference", methods)):
        table(OUT / f"{name}.csv", rows)
    summary = {"timing_scope": "Original light capture for step and window timings. Formal T0 has episode timing only.",
               "matching": "Same initial cursor, real plan calls, and exact covered logical FLOPs/read/write, with at least two additional adjacent plan pairs.",
               "release_schedule": release, "quota_sensitivity": sensitivity,
               "fixed_interval": method_comparison(methods)}
    dump(OUT / "summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
