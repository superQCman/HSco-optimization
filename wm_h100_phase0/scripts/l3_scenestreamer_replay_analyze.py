#!/usr/bin/env python3
"""Summarize logged events, actual decoder work and H100 replay measurements."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from l1_analyze import ROOT, read_json, write_csv
from l1_release_supplement import dump
from l3_screen_summary import snapshot_scope


OUT = ROOT / "analysis/bmk-l3-scenestreamer/recorded-replay"
PAIR_METRICS = ("motion_input_agents", "active_queries", "decoder_calls", "motion_query_slots", "motion_query_active",
                "motion_cache_slots", "motion_map_edges", "motion_self_edges", "motion_sparse_edges",
                "step_sparse_edges", "step_gpu_stream_ms", "motion_gpu_stream_ms")


def group_steps(items):
    result = defaultdict(list)
    for event in items:
        result[event["step"]].append(event)
    return result


def text_shape(shape):
    return "x".join(map(str, shape))


def scene_steps(run, result):
    folder = run / Path(result["file"]).stem
    events = read_json(folder / "logged_events.json")
    logic = read_json(folder / "logical_work.json")
    calls = group_steps(logic["decoder_calls"])
    attention = group_steps(logic["attention"])
    rows = []
    for event in events:
        step = event["step"]
        phases = Counter(call["stage"] for call in calls[step])
        motion, = (call for call in calls[step] if call["stage"] == "motion")
        work = [a for a in attention[step] if a["stage"] == "motion"]
        map_attention = next(a for a in work if a["module"] == "decoder.layers.0.all_to_map_attention")
        self_attention = next(a for a in work if a["module"] == "decoder.layers.0.all_to_all_attention")
        whole_time = [t0["step_gpu_stream_ms"][step] for t0 in result["t0"]]
        motion_time = [t0["motion_gpu_stream_ms"][step] for t0 in result["t0"]]
        row = {"scene": result["scene_id"], "file": result["file"], "step": step,
               "agent_slots": event["agent_slots"], "visible_agents": event["visible_agents"],
               "motion_input_agents": event["motion_input_agents"], "trafficgen": event["trafficgen"],
               "trafficlight_from_log": event["trafficlight_from_log"],
               "trafficlights_visible_in_log": event["trafficlights_visible_in_log"],
               "active_queries": sum(call["active_input_tokens"] for call in calls[step]),
               "decoder_calls": len(calls[step]), "trafficlight_decoder_calls": phases["traffic_light"],
               "trafficgen_decoder_calls": phases["trafficgen"], "motion_decoder_calls": phases["motion"],
               "motion_query_slots": motion["input_token_slots"], "motion_query_active": motion["active_input_tokens"],
               "motion_cache_slots": motion["cached_tokens"], "motion_total_token_slots": motion["all_token_slots"],
               "motion_map_query_shape": text_shape(map_attention["query_shape"]),
               "motion_map_key_shape": text_shape(map_attention["key_input_shape"]),
               "motion_map_edge_shape": text_shape(map_attention["edge_index_shape"]),
               "motion_self_key_input_shape": text_shape(self_attention["key_input_shape"]),
               "motion_self_cached_keys": self_attention["cached_keys"],
               "motion_self_edge_shape": text_shape(self_attention["edge_index_shape"]),
               "motion_map_edges": map_attention["edges"], "motion_self_edges": self_attention["edges"],
               "motion_sparse_edges": sum(a["edges"] for a in work),
               "step_sparse_edges": sum(a["edges"] for a in attention[step]),
               "step_gpu_stream_ms": median(whole_time), "step_gpu_stream_min_ms": min(whole_time),
               "step_gpu_stream_max_ms": max(whole_time), "motion_gpu_stream_ms": median(motion_time),
               "motion_gpu_stream_min_ms": min(motion_time), "motion_gpu_stream_max_ms": max(motion_time),
               **{key[:-4]: len(event[key]) for key in
                  ("visible_enter_ids", "visible_exit_ids", "input_enter_ids", "input_exit_ids",
                   "visible_and_input_enter_ids", "visible_and_input_exit_ids")}}
        rows.append(row)
    return rows, events


def matched_pairs(rows, events):
    pairs = []
    no_visible_trafficlights = all(row["trafficlights_visible_in_log"] == 0 for row in rows)
    for after in range(1, len(rows)):
        for before in range(max(0, after - 2), after):
            first, last = rows[before], rows[after]
            crossed_startup = first["trafficlight_from_log"] != last["trafficlight_from_log"]
            if first["trafficgen"] != last["trafficgen"] or (crossed_startup and not no_visible_trafficlights):
                continue
            old, new = (set(events[index]["input_ids"]) for index in (before, after))
            previous, current = (set(events[index]["visible_ids"]) for index in (before, after))
            added, exited = new - old, old - new
            visible_added, visible_exited = len(added & (current - previous)), len(exited & (previous - current))
            if added and not exited and visible_added:
                kind = "entry"
            elif exited and not added and visible_exited:
                kind = "exit"
            elif added or exited:
                kind = "mixed_or_token_only"
            elif any(set(item["input_ids"]) != old or set(item["visible_ids"]) != previous for item in events[before + 1:after + 1]):
                kind = "transient"
            else:
                kind = "stable"
            same_schedule = all(first[key] == last[key] for key in ("trafficlight_decoder_calls", "trafficgen_decoder_calls",
                                                                    "motion_decoder_calls", "motion_map_query_shape", "motion_map_key_shape"))
            if crossed_startup:
                if kind != "entry" or not same_schedule:
                    continue
                kind = "entry_startup"
            pairs.append({"scene": first["scene"], "file": first["file"], "before": before, "after": after,
                          "step_gap": after - before, "event": kind, "matched_call_and_query_template": same_schedule,
                          "entered": len(added), "exited": len(exited), "visible_and_entered": visible_added,
                          "visible_and_exited": visible_exited, "trafficgen": first["trafficgen"],
                          "trafficlight_from_log": first["trafficlight_from_log"],
                          **{f"{side}_{key}": row[key] for side, row in (("before", first), ("after", last)) for key in PAIR_METRICS},
                          **{f"change_{key}": last[key] / first[key] - 1 for key in ("motion_sparse_edges", "step_sparse_edges",
                                                                                    "motion_gpu_stream_ms", "step_gpu_stream_ms")}})
    return pairs


def group_summary(pairs):
    output = {}
    keys = ("change_motion_sparse_edges", "change_step_sparse_edges", "change_step_gpu_stream_ms", "change_motion_gpu_stream_ms")
    for kind in ("entry", "entry_startup", "exit", "stable", "mixed_or_token_only", "transient"):
        group = defaultdict(list)
        for pair in pairs:
            if pair["event"] == kind and pair["matched_call_and_query_template"]:
                group[pair["scene"]].append(pair)
        if group:
            output[kind] = {"pairs": sum(map(len, group.values())), "scenes": len(group),
                            **{key: median(median(row[key] for row in scene) for scene in group.values()) for key in keys}}
    return output


def representatives(pairs):
    output = []
    for kind in ("entry", "exit"):
        choices = [pair for pair in pairs if pair["event"] == kind and pair["matched_call_and_query_template"]]
        if not choices and kind == "entry":
            choices = [pair for pair in pairs if pair["event"] == "entry_startup"]
        if choices:
            output.append(max(choices, key=lambda pair: (abs(pair["change_motion_sparse_edges"]), pair["scene"], -pair["after"])))
    return output


def activity_summary(paths, selected, config):
    runs, rows = [], []
    labels = {item["event"]: item for item in selected}
    for path in paths:
        run = path.resolve()
        data = read_json(run / "activity_summary.json")
        runs.append(snapshot_scope(run, config))
        for case in data["cases"]:
            target = labels[case["event"]]
            before, after = case["before"], case["after"]
            if (case["scene"] != target["scene"] or case["source_run"] != target["source_run"]
                    or before["step"] != target["before"] or after["step"] != target["after"]
                    or not case["same_predictions_as_pilot"]):
                raise ValueError("Activity capture failed to reproduce the chosen replay comparison")
            rows.append({"event": case["event"], "scene": case["scene"], "source": str(run.relative_to(ROOT)),
                         "before": before["step"], "after": after["step"],
                         "before_kernel_count": before["gpu_kernel_count"], "after_kernel_count": after["gpu_kernel_count"],
                         "before_kernel_busy_ms": before["gpu_kernel_busy_us"] / 1000,
                         "after_kernel_busy_ms": after["gpu_kernel_busy_us"] / 1000,
                         "kernel_busy_change": case["kernel_busy_change"]})
    write_csv(OUT / "activity_kernel_metrics.csv", rows, rows[0].keys())
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["event"]].append(row)
    cases = {}
    for event, trials in grouped.items():
        changes = [item["kernel_busy_change"] for item in trials]
        cases[event] = {"repeats": len(trials), "before_kernel_busy_ms": median(x["before_kernel_busy_ms"] for x in trials),
                        "after_kernel_busy_ms": median(x["after_kernel_busy_ms"] for x in trials),
                        "change_range": [min(changes), max(changes)]}
    return {"runs": runs, "cases": cases, "timing_scope": "CUPTI kernel time union in a single stepped replay process"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--activity", type=Path, action="append")
    args = parser.parse_args()
    run = args.run.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    config = read_json(run / "run_config.json")
    results = read_json(run / "summary.json")
    if len(results) != len(config["inputs"]) or any(row["status"] != "complete" or not row["same_predictions"] for row in results):
        raise ValueError("All replay cases and their checked light runs must complete")
    steps, pairs = [], []
    for result in results:
        matched, events = scene_steps(run, result)
        steps.extend(matched)
        pairs.extend({**pair, "source_run": str(run.relative_to(ROOT))} for pair in matched_pairs(matched, events))
    selected = representatives(pairs)
    write_csv(OUT / "step_metrics.csv", steps, steps[0].keys())
    write_csv(OUT / "event_pairs.csv", pairs, pairs[0].keys())
    dump(OUT / "activity_targets.json", {"scope": "Matched phases and call shapes, with separately labeled startup entry fallback on a no-light scene when no late pure entry matched; selection on Motion edges only",
                                        "run": str(run.relative_to(ROOT)), "cases": selected})
    summary = {"scenes": len(results), "steps": len(steps), "source": str(run.relative_to(ROOT)),
               "gpu_snapshot": snapshot_scope(run, config),
               "event_counts": {key: sum(row[key] for row in steps) for key in ("visible_enter", "visible_exit", "input_enter", "input_exit",
                                                                                  "visible_and_input_enter", "visible_and_input_exit")},
               "decoder_calls_per_scene": {row["scene_id"]: row["decoder_calls"] for row in results},
               "decoder_calls_per_step": dict(Counter(row["decoder_calls"] for row in steps)),
               "same_phase_pair_counts": dict(Counter(row["event"] for row in pairs)),
               "matched_pair_medians_across_scenes": group_summary(pairs), "representative_cases": selected}
    if args.activity:
        summary["activity"] = activity_summary(args.activity, selected, config)
    dump(OUT / "summary.json", summary)
    print(summary["event_counts"], summary["matched_pair_medians_across_scenes"])
    for item in selected:
        print(item["event"], item["scene"], item["before"], item["after"], item["change_motion_sparse_edges"])


if __name__ == "__main__":
    main()
