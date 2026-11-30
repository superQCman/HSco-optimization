#!/usr/bin/env python3
"""Summarize Phase 0 episodes without treating repeats or steps as independent."""

import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median


ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs/bmk-l1-tdmpc2-adarep"


def read_json(path):
    return json.loads(path.read_text())


def read_jsonl(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def write_csv(path, rows, fields):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def percentile(values, p):
    ordered = sorted(values)
    if not ordered:
        return None
    position = (len(ordered) - 1) * p
    index = int(position)
    next_value = ordered[min(index + 1, len(ordered) - 1)]
    return ordered[index] + (position - index) * (next_value - ordered[index])


def bootstrap_interval(strata, formal):
    if not formal or not strata or any(len(values) < 3 for values in strata):
        return None
    rng = random.Random(40109)
    replicates = [mean(mean(rng.choices(values, k=len(values))) for values in strata) for _ in range(10000)]
    return [percentile(replicates, 0.025), percentile(replicates, 0.975)]


def estimate(values_by_task, formal):
    strata = list(values_by_task.values())
    intervals = bootstrap_interval(strata, formal)
    by_task = {
        task: {"estimate": mean(values), "n": len(values),
               "ci_95": intervals if len(strata) == 1 else bootstrap_interval([values], formal)}
        for task, values in values_by_task.items()
    }
    return {"estimate": mean(mean(values) for values in strata) if strata else None,
            "ci_95": intervals, "n": sum(map(len, strata)), "by_task": by_task}


def summarize_natural(run, result, decisions, step_timings, operators):
    task, seed = result["task"], result["seed"]
    eligible = [d for d in decisions if d["trigger"] in ("deviation_exceeded", "reuse_suffix")]
    early = sum(d["selected_path"] == "replan" for d in eligible)
    matches = defaultdict(lambda: defaultdict(list))
    timestep = {entry["step"]: entry for entry in step_timings}
    modeled_by_step = defaultdict(lambda: [0, 0, 0])
    demand_fields = ("logical_flops", "logical_read_bytes", "logical_write_bytes")
    for operator in operators:
        if operator["logical_flops"] is not None:
            step = int(operator["op_id"].rsplit(":", 1)[1])
            for pos, field in enumerate(demand_fields):
                modeled_by_step[step][pos] += operator[field]
    for d in eligible:
        step = int(d["decision_id"].rsplit(":", 1)[1])
        band = step // 50
        matches[(d["cursor_before"], band)][d["selected_path"]].append(
            (timestep[step]["action_ns"], *modeled_by_step[step])
        )
    compare = []
    for (cursor, band), paths in sorted(matches.items()):
        recompute, reuse = paths.get("replan", []), paths.get("reuse", [])
        if recompute and reuse:
            row = {"task": task, "seed": seed, "run": run, "cursor": cursor, "window": band,
                   "replan_n": len(recompute), "reuse_n": len(reuse)}
            for column, metric in enumerate(("action_ns", *demand_fields)):
                slower = median(row[column] for row in recompute)
                faster = median(row[column] for row in reuse)
                row[f"replan_{metric}"] = slower
                row[f"reuse_{metric}"] = faster
                row["relative_time_saved" if column == 0 else f"relative_{metric}_saved"] = (
                    1.0 - faster / slower if slower else None
                )
            compare.append(row)
    replans = [int(d["decision_id"].rsplit(":", 1)[1]) for d in decisions if d["selected_path"] == "replan"]
    intervals = [b - a for a, b in zip(replans, replans[1:])]
    row = {"task": task, "seed": seed, "run": run, "steps": result["steps"], "replans": len(replans),
           "early_replans": early, "eligible_steps": len(eligible), "reuses": len(eligible) - early,
           "forced_exhaustion": result["reason_counts"].get("plan_exhausted", 0),
           "early_fraction": early / len(eligible) if eligible else None,
           "interval_p10": percentile(intervals, 0.1), "interval_p50": percentile(intervals, 0.5),
           "interval_p90": percentile(intervals, 0.9), "matched_windows": len(compare),
           "normalized_return": result["normalized_return"]}
    return row, compare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True)
    parser.add_argument("--runs", nargs="+", required=True)
    parser.add_argument("--formal", action="store_true")
    args = parser.parse_args()
    output = ROOT / "analysis/bmk-l1-tdmpc2-adarep" / args.label
    output.mkdir(parents=True, exist_ok=True)
    successes, failures, timing_rows, demand, dynamics, matches, samples = ([] for _ in range(7))
    trace_inputs = set()
    seed_paths = defaultdict(lambda: defaultdict(set))

    for label in args.runs:
        run = RUNS / label
        episodes = run / "episodes"
        if not episodes.is_dir():
            raise FileNotFoundError(f"No saved attempts for {label}")
        for directory in sorted(path for path in episodes.iterdir() if path.is_dir()):
            relative = str(directory.relative_to(ROOT))
            if (directory / "failure.json").is_file():
                failures.append({"path": relative, **read_json(directory / "failure.json")})
                continue
            result = read_json(directory / "result.json")
            physical = read_json(directory / "h100_observations/episode.json")
            capture = result["capture"]
            row = {"run": label, "path": relative, "task": result["task"], "seed": result["seed"],
                   "method": result["method"], "capture": capture, "steps": result["steps"],
                   "service_ms": physical["service_e2e"] / 1e6, "episode_return": result["episode_return"],
                   "normalized_return": result["normalized_return"], "replans": result["replans"],
                   "dynamics_calls": result["dynamics_model_calls"], "dynamics_rows": result["dynamics_state_rows"],
                   "new_compile_graphs": result.get("new_compile_graphs"),
                   "controller_wall_fraction": (sum(step["action_ns"] for step in physical["steps"]) / physical["service_e2e"]
                                                if physical["steps"] else None),
                   "action_sha256": result["action_sha256"], "reward_sha256": result["reward_sha256"]}
            timing_rows.append(row)
            ir = directory / "logical_ir"
            sample = {"path": relative, "task": row["task"], "seed": row["seed"], "method": row["method"],
                      "capture": capture, "logical_signature": None}
            if ir.is_dir():
                manifest = read_json(ir / "manifest.json")
                sample["logical_signature"] = manifest["logical_signature"]
                validation = read_json(ir / "ir_validation.json")
                if not all(validation["checks"].values()):
                    raise ValueError(f"Invalid logical graph {relative}")
                for item in read_jsonl(ir / "metrics.jsonl"):
                    demand.append({"path": relative, "task": row["task"], "seed": row["seed"],
                                   "method": row["method"], **item})
                key = row["task"], row["seed"]
                if row["method"] == "adarep" and key not in trace_inputs:
                    trace_inputs.add(key)
                    decisions = read_jsonl(ir / "decisions.jsonl")
                    dynamic, compare = summarize_natural(label, result, decisions, physical["steps"],
                                                        read_jsonl(ir / "operators.jsonl"))
                    dynamics.append(dynamic)
                    matches.extend(compare)
                    for d in decisions:
                        if d["trigger"] in ("deviation_exceeded", "reuse_suffix"):
                            step = int(d["decision_id"].rsplit(":", 1)[1])
                            seed_paths[(row["task"], step, d["cursor_before"])][d["selected_path"]].add(row["seed"])
            samples.append(sample)
            if capture == "t0" or (not args.formal and capture == "light"):
                successes.append(row)

    pairs = defaultdict(lambda: defaultdict(list))
    for row in successes:
        pairs[(row["task"], row["seed"])][row["method"]].append(row)
    effects = defaultdict(lambda: defaultdict(list))
    quality_rows = []
    for (task, seed), methods in sorted(pairs.items()):
        if "baseline" not in methods:
            continue
        baseline = methods["baseline"]
        for method in ("fixed", "adarep"):
            if method not in methods:
                continue
            other = methods[method]
            quality_row = {"task": task, "seed": seed, "method": method, "replicates_baseline": len(baseline),
                           "replicates_method": len(other), "normalized_baseline": median(r["normalized_return"] for r in baseline),
                           "normalized_method": median(r["normalized_return"] for r in other)}
            quality_row["change"] = quality_row["normalized_method"] - quality_row["normalized_baseline"]
            quality_rows.append(quality_row)
            effects[(method, "normalized_return_change")][task].append(quality_row["change"])
            for field in ("service_ms", "dynamics_calls", "dynamics_rows", "replans"):
                denom = median(r[field] for r in baseline)
                numer = median(r[field] for r in other)
                effects[(method, f"{field}_saved")][task].append(1 - numer / denom)

    natural_by_task = defaultdict(list)
    for row in dynamics:
        natural_by_task[row["task"]].append(row)
    natural = {}
    for task, rows in sorted(natural_by_task.items()):
        denominators = sum(item["eligible_steps"] for item in rows)
        early = sum(item["early_replans"] for item in rows)
        p10 = percentile([item["replans"] for item in rows], 0.1)
        p90 = percentile([item["replans"] for item in rows], 0.9)
        same_step = sum(bool(paths["replan"] and paths["reuse"])
                        for (t, _, _), paths in seed_paths.items() if t == task)
        natural[task] = {"n": len(rows), "eligible_steps": denominators, "early_replans": early,
                         "rate": early / denominators if denominators else None,
                         "episodes_with_early_replan": sum(item["early_replans"] > 0 for item in rows),
                         "episodes_with_reuse": sum(item["reuses"] > 0 for item in rows),
                         "same_step_cursor_disagreement_groups": same_step,
                         "replan_p10": p10, "replan_p90": p90, "replan_p90_p10": p90 / p10 if p10 else None}
    match_per_trial = defaultdict(lambda: defaultdict(list))
    natural_metrics = ("relative_time_saved", "relative_logical_flops_saved",
                       "relative_logical_read_bytes_saved", "relative_logical_write_bytes_saved")
    for row in matches:
        for field in natural_metrics:
            if row[field] is not None:
                match_per_trial[(row["task"], row["seed"])][field].append(row[field])
    match_effect = defaultdict(lambda: defaultdict(list))
    for (task, _), fields in match_per_trial.items():
        for field, values in fields.items():
            match_effect[field][task].append(mean(values))

    capture_pairs = defaultdict(lambda: defaultdict(list))
    for row in timing_rows:
        capture_pairs[(row["task"], row["seed"], row["method"])][row["capture"]].append(row)
    overhead_rows = []
    for (task, seed, method), observation in sorted(capture_pairs.items()):
        baseline = observation.get("t0", [])
        if not baseline:
            continue
        for capture in ("light", "timeline"):
            for row in observation.get(capture, []):
                denominator = median(item["service_ms"] for item in baseline)
                overhead_rows.append({"task": task, "seed": seed, "method": method, "capture": capture,
                                      "trace_path": row["path"], "t0_repeats": len(baseline),
                                      "median_t0_ms": denominator, "trace_ms": row["service_ms"],
                                      "relative_timing_change": row["service_ms"] / denominator - 1,
                                      "all_actions_match": all(item["action_sha256"] == row["action_sha256"] for item in baseline),
                                      "all_rewards_match": all(item["reward_sha256"] == row["reward_sha256"] for item in baseline)})

    result = {"formal": args.formal, "runs": args.runs, "attempts": len(timing_rows) + len(failures),
              "failed_attempts": failures, "n_by_capture": dict(Counter(r["capture"] for r in timing_rows)),
              "protocol_unit": "task/initial seed. Repeats aggregated by median before stratified bootstrap",
              "quality_by_method": {method: [r for r in quality_rows if r["method"] == method]
                                    for method in ("fixed", "adarep")},
              "natural_dynamicity": natural,
              "matched_natural_controller_time_saved": estimate(match_effect["relative_time_saved"], args.formal),
              "matched_natural_modeled_demand": {field: estimate(match_effect[field], args.formal)
                                                  for field in natural_metrics[1:]},
              "matched_natural_scope": "light observation CPU wall time for controller action, same episode, plan cursor and 50-step window",
              "new_compile_graphs_measured": sum(r["new_compile_graphs"] or 0 for r in timing_rows),
              "new_compile_graphs_unrecorded_attempts": sum(r["new_compile_graphs"] is None for r in timing_rows),
              "capture_comparisons": len(overhead_rows),
              "capture_action_comparisons_all_match": all(r["all_actions_match"] for r in overhead_rows) if overhead_rows else None,
              "paired_method_effects": {f"{method}_{metric}": estimate(data, args.formal)
                                        for (method, metric), data in effects.items()}}
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    (output / "samples.json").write_text(json.dumps({"successful": samples, "failed": failures}, indent=2) + "\n")
    for name, rows in (("g1_path_distribution", dynamics), ("g2_natural_matched", matches),
                       ("g1_dynamic", [{"task": task, **stats} for task, stats in natural.items()]),
                       ("g2_timing", timing_rows), ("g2_demand", demand), ("g2_quality", quality_rows),
                       ("g2_overhead", overhead_rows)):
        if rows:
            write_csv(output / f"{name}.csv", rows, rows[0].keys())
    print(json.dumps({key: result[key] for key in ("attempts", "n_by_capture", "natural_dynamicity",
                                                   "matched_natural_controller_time_saved", "paired_method_effects")}, indent=2))


if __name__ == "__main__":
    main()
