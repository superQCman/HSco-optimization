#!/usr/bin/env python3
"""Verify decoded videos, identical I2W settings, and actual author cache events."""

import argparse
import json
import re
from pathlib import Path

import av
import yaml

from fetch_tdmpc2 import sha256


SCENES = ("bus_terminal", "robot_welding")
REQUESTED_FRAMES = 77
PILOT_MANIFEST = Path("deployment/bmk-l2-cosmos-worldcache/pai_bench/pilot/prepared_inputs.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("method", choices=("baseline", "worldcache"))
    parser.add_argument("--suite", choices=("smoke", "pilot"), default="smoke")
    args = parser.parse_args()
    scenes = (tuple(sample["video_id"] for sample in json.loads(PILOT_MANIFEST.read_text())["pilot_samples"])
              if args.suite == "pilot" else SCENES)
    log_path = args.run / "outputs" / "debug.log"
    log = log_path.read_text()
    source_commit = args.run / "source_commit.txt"
    native_smoke = args.method == "baseline" and args.suite == "smoke" and source_commit.is_file()
    expected_frames = REQUESTED_FRAMES
    if native_smoke:
        config = yaml.safe_load((args.run / "outputs" / "config.yaml").read_text())["model"]["config"]
        if "Wan2pt1VAEInterface" not in config["tokenizer"]["_target_"]:
            raise SystemExit("This smoke check expects the NVIDIA Wan2.1 tokenizer")
        # Standard native inference decodes the full latent clip at 4× temporal compression.
        expected_frames = 4 * (int(config["state_t"]) - 1) + 1
    counts = [tuple(map(int, result)) for result in re.findall(r"\[WorldCache Summary\] Skipped (\d+)/(\d+) steps", log)]
    blocked = "Guardrail blocked" in log or "checks on prompt are disabled" in log or "checks on video are disabled" in log
    verified = not blocked and log.count("Passed guardrail on prompt") == len(scenes)
    verified &= log.count("Passed guardrail on generated video") == len(scenes)
    videos = []
    for scene in scenes:
        path = args.run / "outputs" / f"{scene}.mp4"
        with av.open(str(path)) as container:
            video = container.streams.video[0]
            rate = float(video.average_rate)
            shapes = [(frame.height, frame.width) for frame in container.decode(video)]
        config = json.loads(path.with_suffix(".json").read_text())
        valid = len(shapes) == expected_frames and set(shapes) == {(704, 1280)} and rate == 16
        valid &= config["seed"] == 0 and config["num_steps"] == 35 and config["inference_type"] == "image2world"
        if native_smoke:
            valid &= config["num_output_frames"] == REQUESTED_FRAMES and not config["enable_autoregressive"]
        verified &= valid
        videos.append({"scene": scene, "frames": len(shapes), "fps": rate,
                       "frame_shapes": sorted(set(shapes)), "sha256": sha256(path), "valid": valid})
    has_cache = any(skipped > 0 for skipped, _ in counts)
    expected_forward_calls = 2 * 35
    if args.method == "worldcache":
        correct_cache_flag = len(counts) == len(scenes) and all(total == expected_forward_calls for _, total in counts)
        if args.suite == "smoke":
            correct_cache_flag &= has_cache
    else:
        correct_cache_flag = not counts
    request_record = args.run / "pilot_requests.jsonl"
    request_check = True
    if args.suite == "pilot":
        requests = [json.loads(line) for line in request_record.read_text().splitlines()]
        request_check = tuple(row["scene"] for row in requests) == scenes and all(
            row["success"] and isinstance(row["denoise_wall_ns"], int)
            and 0 < row["denoise_wall_ns"] <= row["e2e_wall_ns"] for row in requests)
        if args.method == "worldcache":
            emitted = [row["worldcache_forwards"] or [] for row in requests]
            request_check &= all([step["forward_index"] for step in steps] == list(range(expected_forward_calls))
                                 for steps in emitted)
            request_check &= [sum(step["path"] == "feature_reuse" for step in steps) for steps in emitted] == [skipped for skipped, _ in counts]
    result = {"source_kind": "h100_author_sample_smoke" if args.suite == "smoke" else "h100_pai_bench_g_pilot",
              "method": args.method, "videos": videos,
              "denoise_scheduler_steps_per_video": 35, "cfg_network_forwards_per_video_expected": expected_forward_calls,
              "author_output_log": str(log_path), "cache_network_call_counts_author_logs": counts,
              "cache_seen": has_cache, "pilot_trace_and_time_valid": request_check if args.suite == "pilot" else None,
              "passed": verified and correct_cache_flag and request_check}
    if native_smoke:
        safety_records = [json.JSONDecoder().raw_decode(part)[0] for part in log.split("Frames data: ")[1:]]
        classifiers_passed = len(safety_records) == len(scenes) and all(
            record["is_safe"] and len(record["frame_scores"]) == expected_frames for record in safety_records
        ) and "Failed to run safety classifier on frame_number" not in log
        result["source_kind"] = "h100_nvidia_standalone_smoke"
        result["passed"] &= classifiers_passed
        result["all_frames_classified_by_guardrail"] = classifiers_passed
        result["requested_frames_per_video"] = REQUESTED_FRAMES
        result["expected_frames_for_native_standard_mode"] = expected_frames
        result["matches_requested_frame_count"] = all(video["frames"] == REQUESTED_FRAMES for video in videos)
        result["upstream_source_commit"] = source_commit.read_text().strip()
        result["configured_denoise_steps_per_video"] = result.pop("denoise_scheduler_steps_per_video")
        result.pop("cfg_network_forwards_per_video_expected")
        console = (args.run / "inference.log").read_text()
        result["logged_completed_scheduler_iteration_counts"] = sorted({
            int(match) for match in re.findall(r"Generating samples:\s+100%.*?\|\s*(\d+)/\1\s", console)
        })
    (args.run / f"{args.suite}_validation.json").write_text(json.dumps(result, indent=2) + "\n")
    if not result["passed"]:
        raise SystemExit("The smoke output or genuine cache event checks failed")


if __name__ == "__main__":
    main()
