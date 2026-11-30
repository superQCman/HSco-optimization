#!/usr/bin/env python3
"""Observe one matching motion step with the published SceneStreamer policy."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

import torch

from l3_scenestreamer_screen import SceneStreamerGenerator, load_model_and_dataset, run_scene, save_json
from l1_timeline_analysis import union_duration


STEP = 8
RANGE = "phase0_scenestreamer_motion_8"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True, choices=("low", "high"))
    parser.add_argument("--mode", required=True, choices=("activity", "ncu"))
    parser.add_argument("--pilot", required=True, type=Path)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    device = torch.device("cuda:0")
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    summary = json.loads((args.pilot / "summary.json").read_text())
    ordered = sorted((row for row in summary if row["status"] == "complete" and row["same_output_with_hooks"]),
                     key=lambda row: (row["active_agents"][STEP], row["scenario_id"]))
    target = ordered[0] if args.case == "low" else ordered[-1]
    expected = target["t0"][0]["trajectory_sha256"]
    model, dataset = load_model_and_dataset(args.checkpoint, device)
    names = list(dataset.data_mapping)
    raw = dataset.create_scene_level_data(target["file"], names.index(target["file"]))
    run_scene(model.model, raw, device)
    original = SceneStreamerGenerator._step_generate_motion
    trace = args.output / "motion_activity.json"
    observations = {}

    def observe(generator, **kwargs):
        if generator.current_step != STEP:
            return original(generator, **kwargs)
        torch.cuda.synchronize()
        if args.mode == "ncu":
            with torch.cuda.nvtx.range(RANGE):
                result = original(generator, **kwargs)
                torch.cuda.synchronize()
            return result
        with torch.profiler.profile(activities=(torch.profiler.ProfilerActivity.CPU, torch.profiler.ProfilerActivity.CUDA)) as capture:
            with torch.profiler.record_function(RANGE):
                result = original(generator, **kwargs)
                torch.cuda.synchronize()
        capture.export_chrome_trace(str(trace))
        events = json.loads(trace.read_text())["traceEvents"]
        kernels = [(event["ts"], event["ts"] + event["dur"]) for event in events if event.get("cat") == "kernel"]
        if not kernels:
            raise ValueError("The CUDA profile contains no kernels in the matched motion call")
        observations.update(gpu_kernel_count=len(kernels), gpu_kernel_union_us=union_duration(kernels))
        return result

    with patch.object(SceneStreamerGenerator, "_step_generate_motion", observe):
        timing, _ = run_scene(model.model, raw, device)
    report = {"scene": target["scenario_id"], "case": args.case, "mode": args.mode, "step": STEP,
              "agents": target["active_agents"][STEP], "same_trajectory_as_t0": timing["trajectory_sha256"] == expected,
              **observations}
    save_json(args.output / "probe_summary.json", report)
    print(report, flush=True)
    if not report["same_trajectory_as_t0"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
