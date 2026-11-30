#!/usr/bin/env python3
"""Summarize the limited WorldParticle and SceneStreamer measurements."""

import argparse
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median

from l1_analyze import ROOT, percentile, read_json, write_csv
from l1_release_supplement import dump


OUT = ROOT / "analysis/bmk-l3-screen"


def distribution(values):
    p10, p90 = (percentile(values, p) for p in (.1, .9))
    return {"min": min(values), "p10": p10, "median": median(values), "p90": p90, "max": max(values),
            "p90_p10": p90 / p10 if p10 > 0 else None}


def active_processes(path):
    return len([line for line in path.read_text().splitlines()[3:] if line.split(",", 1)[0].strip().isdecimal()])


def snapshot_scope(run, config):
    if not config["device"].startswith("cuda"):
        return None
    return {"at_launch": active_processes(run / "gpu_before.csv"), "after_execution": active_processes(run / "gpu_after.csv"),
            "source": str(run.relative_to(ROOT))}


def scenestreamer(run):
    config = read_json(run / "run_config.json")
    results = read_json(run / "summary.json")
    steps = defaultdict(dict)
    rows = []
    for result in results:
        if result["status"] != "complete":
            continue
        folder = run / Path(result["file"]).stem
        logical = read_json(folder / "logical_work.json")
        by_step = defaultdict(list)
        for event in logical["attention"]:
            if event["stage"] == "motion":
                by_step[event["step"]].append(event)
        for step, events in by_step.items():
            steps[step][result["scenario_id"]] = (tuple(item["module"] for item in events), sum(item["edges"] for item in events))
        times = [item.get("gpu_rollout_stream_ms") for item in result["t0"] if item.get("gpu_rollout_stream_ms") is not None]
        rows.append({"scene": result["scenario_id"], "agents_min": min(result["active_agents"]),
                     "agents_max": max(result["active_agents"]), "arrivals": result["arrivals"], "exits": result["retired"],
                     "decoder_invocations": result["decoder_calls"], "motion_edge_instances": result["motion_edges"],
                     "all_sparse_attention_edge_instances": result["actual_sparse_edges"],
                     "motion_linear_flops": logical["linear_flops_by_stage"]["motion"],
                     "motion_linear_operand_bytes": logical["linear_operand_bytes_by_stage"]["motion"],
                     "motion_sparse_pair_flops_lower_bound": sum(item["attention_pair_flops_lower_bound"] for events in by_step.values() for item in events),
                     "max_motion_query_slots": max(item["input_token_slots"] for item in logical["decoder_calls"] if item["stage"] == "motion"),
                     "max_motion_kv_slots_including_cache": max(item["all_token_slots"] for item in logical["decoder_calls"] if item["stage"] == "motion"),
                     "rollout_wall_ms": median(item["rollout_wall_ns"] for item in result["t0"]) / 1e6,
                     "gpu_stream_window_ms": median(times) if times else None, "same_trajectory_with_hooks": result["same_output_with_hooks"]})
    matched = [{"decode_step": step, **distribution([edge for _, edge in entries.values()])}
               for step, entries in sorted(steps.items())
               if len(entries) == len(rows) and len({signature for signature, _ in entries.values()}) == 1]
    write_csv(OUT / "scenestreamer_scene_metrics.csv", rows, rows[0].keys())
    if matched:
        write_csv(OUT / "scenestreamer_same_step_edges.csv", matched, matched[0].keys())
    fields = ("motion_edge_instances", "decoder_invocations", "motion_linear_flops", "motion_linear_operand_bytes",
              "rollout_wall_ms", "gpu_stream_window_ms")
    return {"completed_scenes": len(rows), "attempted_scenes": len(results), "same_trajectory_with_hooks": sum(row["same_trajectory_with_hooks"] for row in rows),
            "is_independent_validation": False, "arrivals": sum(row["arrivals"] for row in rows), "exits": sum(row["exits"] for row in rows),
            "same_step_same_template_comparisons": len(matched),
            "matched_step_edge_ratio_range": [min(row["p90_p10"] for row in matched), max(row["p90_p10"] for row in matched)] if matched else None,
            "results": {key: distribution([r[key] for r in rows if r[key] is not None]) for key in fields
                        if any(r[key] is not None for r in rows)},
            "gpu_snapshot": snapshot_scope(run, config), "timing_scope": "CUDA stream intervals include submission gaps",
            "source": str(run.relative_to(ROOT))}


def worldparticle(run, output_name="worldparticle_window_metrics.csv"):
    config = read_json(run / "run_config.json")
    results = read_json(run / "summary.json")
    rows = []
    for result in results:
        if result["status"] != "complete":
            continue
        trace = read_json(run / f"{result['scene']}-{result['start_frame']:03}" / "logical_work.json")
        conv = [item for item in trace if item["kind"] == "continuous_conv"]
        attention = [item for item in trace if item["kind"] == "attention"]
        tokens = {item["count"] for item in trace if item["kind"] == "super_tokens"}
        gpu = [sum(item["gpu_stream_ms_by_step"]) for item in result["t0"] if item["gpu_stream_ms_by_step"]]
        steps = result["t0"][0]["steps"]
        rows.append({"scene": result["scene"], "frame": result["start_frame"], "particles": result["t0"][0]["particles"],
                     "steps": steps, "super_tokens_min": min(tokens), "super_tokens_max": max(tokens),
                     "continuous_conv_edge_instances": sum(item["edges"] for item in conv),
                     "fluid_fluid_edge_instances": sum(item["edges"] for item in conv if item["module"].endswith(".conv0_fluid")),
                     "fluid_obstacle_edge_instances": sum(item["edges"] for item in conv if item["module"].endswith(".conv0_obstacle")),
                     "conv_channel_pair_flops": sum(item["channel_pair_flops"] for item in conv),
                     "conv_operand_bytes": sum(item["operand_bytes"] for item in conv),
                     "attention_pairs": sum(item["logical_attention_pairs"] for item in attention),
                     "attention_qk_and_weighted_value_flops": sum(item["qk_and_weighted_value_flops"] for item in attention),
                     "rollout_wall_ms": median(item["rollout_wall_ns"] for item in result["t0"]) / 1e6,
                     "gpu_stream_window_ms": median(gpu) if gpu else None,
                     "same_t0_trajectory": len({item["trajectory_sha256"] for item in result["t0"]}) == 1,
                     "same_trajectory_with_hooks": result["same_output_with_hooks"],
                     "paired_within_tolerance": result.get("hook_output_within_tolerance"),
                     "max_position_difference": result.get("hook_output_max_abs_position_difference"),
                     "max_velocity_difference": result.get("hook_output_max_abs_velocity_difference")})
    if rows:
        write_csv(OUT / output_name, rows, rows[0].keys())
    fields = ("continuous_conv_edge_instances", "fluid_fluid_edge_instances", "fluid_obstacle_edge_instances",
              "attention_pairs", "rollout_wall_ms", "gpu_stream_window_ms")
    return {"completed_windows": len(rows), "attempted_windows": len(results), "independent_scenes": len({r["scene"] for r in rows}),
            "gpu_snapshot": snapshot_scope(run, config), "backend": config["attention_backend"], "particles": sorted({r["particles"] for r in rows}),
            "same_t0_trajectory": sum(r["same_t0_trajectory"] for r in rows),
            "paired_within_tolerance": sum(r["paired_within_tolerance"] is True for r in rows),
            "results": {key: distribution([r[key] for r in rows if r[key] is not None]) for key in fields
                        if any(r[key] is not None for r in rows)}, "source": str(run.relative_to(ROOT))}


def motion_probe(scenestreamer_run):
    base = ROOT / "runs/bmk-l3-scenestreamer"
    scenes = {item["scenario_id"]: scenestreamer_run / Path(item["file"]).stem
              for item in read_json(scenestreamer_run / "summary.json") if item["status"] == "complete"}
    rows = []
    templates = []
    for case in ("low", "high"):
        activity = base / f"motion-activity-{case}-v1" / "probe_summary.json"
        counters = base / f"motion-ncu-{case}-v1" / "hbm.csv"
        if not activity.is_file() or not counters.is_file():
            return None
        row = read_json(activity)
        report = read_json(counters.with_name("probe_summary.json"))
        if row["scene"] != report["scene"] or not all(v["same_trajectory_as_t0"] for v in (row, report)):
            raise ValueError("Matched motion probe changed the original scenario or trajectory")
        logical_path = scenes[row["scene"]] / "logical_work.json"
        logical = read_json(logical_path)
        step = row["step"]
        decoder, = (event for event in logical["decoder_calls"] if event["stage"] == "motion" and event["step"] == step)
        events = [event for event in logical["attention"] if event["stage"] == "motion" and event["step"] == step]
        map_attention = next(event for event in events if event["module"].endswith("all_to_map_attention"))
        templates.append((row["step"], tuple(event["module"] for event in events)))
        row.update(active_input_tokens=decoder["active_input_tokens"], cached_tokens=decoder["cached_tokens"],
                   input_token_slots=decoder["input_token_slots"], total_token_slots=decoder["all_token_slots"],
                   sparse_attention_calls=len(events), sparse_edges=sum(event["edges"] for event in events),
                   map_query_shape="x".join(map(str, map_attention["query_shape"])),
                   map_key_shape="x".join(map(str, map_attention["key_input_shape"])),
                   logical_evidence=str(logical_path.relative_to(ROOT)))
        with counters.open() as stream:
            units, values = tuple(csv.DictReader(stream))
        scales = {"byte": 1, "kbyte": 1000, "mbyte": 1000**2, "gbyte": 1000**3}
        for direction in ("read", "write"):
            name = f"dram__bytes_{direction}.sum"
            row[f"hbm_{direction}_bytes"] = round(float(values[name].replace(",", "")) * scales[units[name].lower()])
        row["hbm_total_bytes"] = row["hbm_read_bytes"] + row["hbm_write_bytes"]
        row.update(kernel_evidence=str(activity.relative_to(ROOT)), counter_evidence=str(counters.relative_to(ROOT)))
        rows.append(row)
    if templates[0] != templates[1]:
        raise ValueError("Motion cases did not share the measured step and attention template")
    write_csv(OUT / "scenestreamer_motion_probe.csv", rows, rows[0].keys())
    low, high = rows
    return {"scope": "Two representative author inputs, zero-indexed Motion step 8, clocks and GPU caches left at their existing settings.",
            "kernel_busy_ratio": high["gpu_kernel_union_us"] / low["gpu_kernel_union_us"],
            "hbm_total_ratio": high["hbm_total_bytes"] / low["hbm_total_bytes"], "cases": rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenestreamer", required=True, type=Path)
    parser.add_argument("--worldparticle", type=Path)
    parser.add_argument("--worldparticle-sdpa-reference", type=Path)
    parser.add_argument("--worldparticle-activity", type=Path)
    args = parser.parse_args()
    scenestreamer_run = args.scenestreamer.resolve()
    summary = {"scenestreamer": scenestreamer(scenestreamer_run),
               "worldparticle": worldparticle(args.worldparticle.resolve()) if args.worldparticle else None,
               "scenestreamer_motion_probe": motion_probe(scenestreamer_run),
               "profile_condition": "Separate GPU activity from host launch gaps and match the same executed stage before NCU."}
    if args.worldparticle_sdpa_reference:
        summary["worldparticle_sdpa_reference"] = worldparticle(args.worldparticle_sdpa_reference.resolve(),
                                                                "worldparticle_sdpa_window_metrics.csv")
    if args.worldparticle_activity:
        activity = args.worldparticle_activity.resolve()
        probe = read_json(activity / "probe_summary.json")
        if probe["attention_backend"] != summary["worldparticle"]["backend"]:
            raise ValueError("Activity probe and WorldParticle pilot used different backends")
        probe["gpu_snapshot"] = snapshot_scope(activity, {"device": "cuda"})
        summary["worldparticle"]["activity_probe"] = probe
        write_csv(OUT / "worldparticle_gpu_activity.csv", probe["cases"], probe["cases"][0].keys())
    dump(OUT / "summary.json", summary)
    print(summary)


if __name__ == "__main__":
    main()
