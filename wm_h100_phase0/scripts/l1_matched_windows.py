#!/usr/bin/env python3
"""Find natural equal-work Walker windows with different planning schedules."""

import json
from collections import defaultdict
from itertools import combinations
from l1_analyze import ROOT, RUNS, read_json, read_jsonl, write_csv


OUT = ROOT / "analysis/bmk-l1-tdmpc2-adarep/formal"
TASK = "walker-walk"


def main():
    frozen = read_json(ROOT / "protocol_frozen.json")["BMK-L1"]
    folder = RUNS / f"formal-light-{TASK}" / "episodes"
    groups = defaultdict(list)
    for seed in frozen["seeds"]:
        episode = folder / f"{TASK}-{seed}-adarep-0"
        events = read_jsonl(episode / "logical_ir/decisions.jsonl")
        timings = read_json(episode / "h100_observations/episode.json")["steps"]
        for start in range(0, len(events), 50):
            decisions = events[start:start + 50]
            sequence = [start + index for index, step in enumerate(decisions) if step["selected_path"] == "replan"]
            metrics = timings[start:start + 50]
            data = {
                "seed": seed, "source": str(episode.relative_to(ROOT)),
                "planner_steps": sequence, "controller_ns": sum(step["action_ns"] for step in metrics),
                "environment_ns": sum(step["env_and_validation_ns"] for step in metrics),
            }
            groups[start, decisions[0]["cursor_before"], len(sequence)].append(data)

    results = []
    for (start, cursor, count), windows in sorted(groups.items()):
        for left, right in combinations(windows, 2):
            if left["planner_steps"] != right["planner_steps"]:
                results.append({"window_start": start, "window_size": 50, "initial_cursor": cursor,
                                "planner_invocations_each": count, "seed_a": left["seed"], "seed_b": right["seed"],
                                "planner_steps_a": json.dumps(left["planner_steps"]),
                                "planner_steps_b": json.dumps(right["planner_steps"]),
                                "controller_ns_a": left["controller_ns"], "controller_ns_b": right["controller_ns"],
                                "environment_ns_a": left["environment_ns"], "environment_ns_b": right["environment_ns"],
                                "episode_path_a": left["source"], "episode_path_b": right["source"]})
    if not results:
        raise ValueError("The frozen data contain no equal-work natural windows with different plan timing")
    write_csv(OUT / "g2_equal_replan_schedule_windows.csv", results, results[0].keys())
    analysis = {
        "matched_pair_count": len(results),
        "independence": "Pairs overlap seeds and time windows; no pair-level confidence interval is justified.",
        "selection": "Same input task, frozen controller, global 50-step band, initial cursor and number of real planner calls. Example is first lexicographically.",
        "attribution": "The timing can reflect initial states, policy trajectories, and GPU and host conditions. The matching confirms different planner schedules at equal call count.",
        "example": results[0],
    }
    (OUT / "g2_equal_replan_schedule_windows.json").write_text(json.dumps(analysis, indent=2) + "\n")


if __name__ == "__main__":
    main()
