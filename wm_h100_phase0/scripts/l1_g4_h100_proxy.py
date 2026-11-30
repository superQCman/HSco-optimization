#!/usr/bin/env python3
"""Validate a route-count latency model on Walker's held-out H100 CPU treatments."""

import argparse
import json
import random
from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import mean, median

from fetch_tdmpc2 import sha256
from l1_analyze import ROOT, RUNS, read_json, read_jsonl, write_csv
from l1_g3_analyze import sample_metrics, verify_cpu, write_json
from l1_g3_run import DESIGN, FORMAL, FROZEN, TASK, run_workload


MODELS = ("training_distribution", "per_episode_logical_counts")
MODEL = FORMAL / "g4_h100_proxy_frozen.json"


def episodes(design, batches):
    for batch in batches:
        group = RUNS / batch["label"] / "episodes"
        treatment = batch["treatment"]
        cpu_state = read_json(group / "cpu_intervention.json")
        throttled = verify_cpu(cpu_state["before"], cpu_state["after"], design, treatment)["nr_throttled"]
        for seed in batch["seeds"]:
            for repeat in range(design["repetitions_per_seed_and_treatment"]):
                path = group / f"{TASK}-{seed}-adarep-{repeat}"
                checks = sample_metrics(path, seed, repeat, treatment, throttled)
                decisions = read_jsonl(path / "logical_ir/decisions.jsonl")
                observations = read_json(path / "h100_observations/episode.json")["steps"]
                if len(decisions) != len(observations) or len(decisions) != 500:
                    raise ValueError("The model requires a complete episode")
                times = Counter()
                counts = Counter()
                for event, observation in zip(decisions, observations):
                    if int(event["decision_id"].rsplit(":", 1)[1]) != observation["step"]:
                        raise ValueError("A logical step does not match its timing record")
                    trigger = event["trigger"]
                    times[trigger] += observation["action_ns"] + observation["env_and_validation_ns"]
                    counts[trigger] += 1
                yield checks, counts, times


def freeze(protocol, design):
    if MODEL.exists():
        raise FileExistsError("Retain the original training freeze")
    if read_json(FORMAL / "g3_summary.json")["status"] != "pass":
        raise ValueError("The proxy requires a validated CPU resource axis")
    wall_by_trigger = defaultdict(Counter)
    steps_by_trigger = defaultdict(Counter)
    residual_by_treatment = defaultdict(list)
    for observation, counts, times in episodes(design, design["batches"]):
        mode = observation["treatment"]
        wall_by_trigger[mode].update(times)
        steps_by_trigger[mode].update(counts)
        residual_by_treatment[mode].append(observation["service_e2e_ns"] - sum(times.values()))
    parameters = {}
    for mode, counts in steps_by_trigger.items():
        parameters[mode] = {"mean_ns_per_step_by_trigger": {name: wall_by_trigger[mode][name] / count for name, count in counts.items()},
                            "mean_train_counts_by_trigger": {name: count / len(residual_by_treatment[mode]) for name, count in counts.items()},
                            "mean_unattributed_ns_per_episode": mean(residual_by_treatment[mode]),
                            "training_episodes": len(residual_by_treatment[mode])}
    holdout = []
    rng = random.Random(2007)
    for stage in ("validation", "test"):
        seeds = [int(seed) for seed, split in protocol["holdout_by_task_seed"][TASK].items() if split == stage]
        rng.shuffle(seeds)
        for index, seed in enumerate(seeds):
            order = ("base", "limited") if index == 0 else ("limited", "base")
            holdout += [{"split": stage, "label": f"g4-proxy-{stage}-{seed}-{mode}", "seeds": [seed], "treatment": mode} for mode in order]
    freeze_record = {"source_kind": "conditional_h100_latency_proxy", "frozen_utc": datetime.now(timezone.utc).isoformat(),
                     "protocol_sha256": sha256(FROZEN), "resource_design_sha256": sha256(DESIGN),
                     "training_batches": design["batches"], "parameters": parameters, "holdout_batches": holdout,
                     "prediction": "Sum route counts times mean calibrated step ns and a per-episode mean residual. Use the training distribution or the measured episode's logical counts with identical parameters.",
                     "limits": "One H100 host, two observed CPU scheduling settings and a fixed 500-step Walker workload. No absolute hardware costs, layout, bandwidth trade-off, or Chiplet candidate selection."}
    write_json(MODEL, freeze_record)


def analyze(design, model):
    rows = []
    for config in model["holdout_batches"]:
        parameters = model["parameters"][config["treatment"]]
        times = parameters["mean_ns_per_step_by_trigger"]
        observations = list(episodes(design, [config]))
        counts = observations[0][1]
        if any(counts != sample[1] for sample in observations):
            raise ValueError("Unexpected route variation among holdout timing repeats")
        actual = median(sample[0]["service_e2e_ns"] for sample in observations)
        for mode, trace in zip(MODELS, (parameters["mean_train_counts_by_trigger"], counts)):
            predicted = parameters["mean_unattributed_ns_per_episode"] + sum(number * times[trigger] for trigger, number in trace.items())
            rows.append({"split": config["split"], "seed": config["seeds"][0], "cpu_treatment": config["treatment"],
                         "model": mode, "predicted_e2e_ns": predicted, "median_actual_e2e_ns": actual,
                         "absolute_relative_error": abs(predicted - actual) / actual, "repeats": len(observations),
                         "evidence": str((RUNS / config["label"]).relative_to(ROOT))})
    summaries = {split: {mode: {"median_abs_relative_error": median(r["absolute_relative_error"] for r in rows if r["split"] == split and r["model"] == mode),
                                "seeds": len({r["seed"] for r in rows if r["split"] == split})} for mode in MODELS}
                 for split in ("validation", "test")}
    write_csv(FORMAL / "g4_h100_proxy_predictions.csv", rows, rows[0].keys())
    result = {"source_kind": model["source_kind"], "scope": model["limits"], "g4_screen_status": "inconclusive",
              "formal_g4_status": "blocked", "regret": None,
              "regret_missing_reason": "The two CPU settings have no equal-budget competing design choice.",
              "holdout_error_by_model_and_split": summaries, "parameters_sha256": sha256(MODEL)}
    write_json(FORMAL / "g4_h100_proxy_summary.json", result)
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "run", "analyze"))
    parser.add_argument("--split", choices=("validation", "test"))
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    protocol = read_json(FROZEN)["BMK-L1"]
    design = read_json(DESIGN)
    if args.mode == "freeze":
        freeze(protocol, design)
    else:
        model = read_json(MODEL)
        if args.mode == "run":
            batches = [row for row in model["holdout_batches"] if args.split is None or row["split"] == args.split]
            if args.resume:
                remaining = []
                for config in batches:
                    path = RUNS / config["label"]
                    if (path / "gpu_after.csv").is_file() and (path / "episodes/cpu_intervention.json").is_file():
                        # Revalidate the entire completed batch before leaving it alone.
                        checked = list(episodes(design, [config]))
                        print(f"Retaining {len(checked)} verified episodes in {config['label']}", flush=True)
                    else:
                        remaining.append(config)
                batches = remaining
            run_workload(protocol, design, batches)
        else:
            analyze(design, model)


if __name__ == "__main__":
    main()
