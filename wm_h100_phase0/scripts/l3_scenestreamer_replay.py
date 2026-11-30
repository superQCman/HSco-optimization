#!/usr/bin/env python3
"""Replay real logged states through the published incremental full-large generator."""

import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import random
import time
import traceback

import numpy as np
import torch

from l3_scenestreamer_screen import (AGENT_UPPER_BOUND, CHECKPOINT_SHA, MOTION_STEPS, SEED, WorkRecorder,
                                     load_model_and_dataset, save_json)
from l1_timeline_analysis import union_duration
from scenestreamer.dataset.preprocessor import TG_SKIP_STEP
from scenestreamer.infer.scenestreamer_generator import SceneStreamerGenerator
from scenestreamer.utils import utils


STATE_FIELDS = {"agent_valid_mask": "decoder/input_action_valid_mask", "agent_position": "decoder/modeled_agent_position",
                "agent_heading": "decoder/modeled_agent_heading", "agent_velocity": "decoder/modeled_agent_velocity"}
STATIC_FIELDS = {"agent_id": "encoder/modeled_agent_id", "agent_type": "decoder/agent_type",
                 "agent_shape": "decoder/current_agent_shape"}


def seed_replay():
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)


def input_events(raw, stride):
    ids = np.asarray(raw["encoder/modeled_agent_id"])
    visible = np.asarray(raw["decoder/agent_valid_mask"])[::stride].astype(bool)
    tokenized = np.asarray(raw["decoder/input_action_valid_mask"]).astype(bool)
    actions = np.asarray(raw["decoder/input_action"])
    trafficlights = np.asarray(raw["encoder/traffic_light_valid_mask"]).astype(bool)
    if (ids.ndim != 1 or np.unique(ids).size != ids.size or ids.size > AGENT_UPPER_BOUND
            or actions.shape != (MOTION_STEPS, ids.size) or visible.shape != actions.shape or tokenized.shape != actions.shape):
        raise ValueError("Unexpected logged horizon, agent slots, IDs or mask dimensions")
    if (tokenized & ~visible).any() or ((actions >= 0) != tokenized).any() or not tokenized[:, 0].all():
        raise ValueError("Logged motion actions do not agree with eligible agent visibility")

    def changes(mask, step):
        if step == 0:
            return [], []
        return (ids[mask[step] & ~mask[step - 1]].tolist(), ids[mask[step - 1] & ~mask[step]].tolist())

    rows = []
    for step in range(MOTION_STEPS):
        visible_in, visible_out = changes(visible, step)
        token_in, token_out = changes(tokenized, step)
        rows.append({"step": step, "agent_slots": ids.size, "visible_agents": int(visible[step].sum()),
                     "motion_input_agents": int(tokenized[step].sum()), "visible_ids": ids[visible[step]].tolist(),
                     "input_ids": ids[tokenized[step]].tolist(), "visible_enter_ids": visible_in,
                     "visible_exit_ids": visible_out, "input_enter_ids": token_in, "input_exit_ids": token_out,
                     "visible_and_input_enter_ids": sorted(set(visible_in) & set(token_in)),
                     "visible_and_input_exit_ids": sorted(set(visible_out) & set(token_out)),
                     "trafficgen": step % TG_SKIP_STEP == 0, "trafficlight_from_log": step < 2,
                     "trafficlights_visible_in_log": int(trafficlights[step].sum())})
    return rows


@torch.inference_mode()
def replay(model, batch, device, recorder=None, captures=None):
    seed_replay()
    generator = SceneStreamerGenerator(model=model, device=device)
    cuda = device.type == "cuda"
    use_events = cuda and recorder is None and captures is None
    if cuda:
        torch.cuda.synchronize(device)
    start = time.perf_counter_ns()
    generator.reset(new_data_dict=batch)
    step_inputs = generator.raw_data_dict
    state_static = {name: step_inputs[key] for name, key in STATIC_FIELDS.items()}
    if cuda:
        torch.cuda.synchronize(device)
    reset_ns = time.perf_counter_ns() - start
    events = [(torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True),
               torch.cuda.Event(enable_timing=True)) for _ in range(MOTION_STEPS)] if use_events else []
    positions, actions = [], []

    def step_begin(step):
        generator.current_step = step
        generator.step_info_dict.update(state_static)
        generator.step_info_dict.update({name: step_inputs[key][:, step] for name, key in STATE_FIELDS.items()})
        generator._step_generate_trafficlight(teacher_forcing=step < 2)
        if step % TG_SKIP_STEP == 0:
            generator._step_generate_trafficgen_no_agent_state(teacher_forcing_from_gt=False, teacher_forcing_dest=True)
        else:
            generator.state = generator.STATE_TRAFFICGEN_SKIPPED

    def motion():
        generator._step_generate_motion(teacher_forcing=True, allow_newly_added=False, teacher_forcing_sdc=False)

    start = time.perf_counter_ns()
    with ExitStack() as stack:
        if recorder is not None:
            recorder.attach(stack, generator)
        for step in range(MOTION_STEPS):
            if captures and step in captures:
                torch.cuda.synchronize(device)
                with torch.profiler.profile(activities=(torch.profiler.ProfilerActivity.CPU,
                                                        torch.profiler.ProfilerActivity.CUDA)) as activity:
                    step_begin(step)
                    motion()
                    torch.cuda.synchronize(device)
                activity.export_chrome_trace(str(captures[step]))
            else:
                if use_events:
                    begin, motion_start, end = events[step]
                    begin.record()
                step_begin(step)
                if use_events:
                    motion_start.record()
                motion()
                if use_events:
                    end.record()
            positions.append(generator.step_info_dict["agent_position"])
            actions.append(generator.step_info_dict["motion_input_action"])
        if cuda:
            torch.cuda.synchronize(device)
    wall_ns = time.perf_counter_ns() - start
    tokens = generator.scenestreamer_tokens
    expected_slots = MOTION_STEPS * (generator.N + generator.L) + len(range(0, MOTION_STEPS, TG_SKIP_STEP)) * generator.G
    if tokens.seq_len != expected_slots or tokens._cache_length != expected_slots:
        raise ValueError("Incremental replay did not retain the full author-defined cache layout")
    pos = torch.stack(positions, dim=1).cpu().numpy()
    action = torch.stack(actions, dim=1).cpu().numpy()
    valid = batch["decoder/input_action_valid_mask"].cpu().numpy().astype(bool)
    if not np.isfinite(pos[valid]).all() or not ((action >= 0) == valid).all():
        raise ValueError("Replay predictions failed validity or did not retain the logged agent mask")
    digest = hashlib.sha256(pos.tobytes() + action.tobytes() + valid.tobytes()).hexdigest()
    timing = {"reset_wall_ns": reset_ns, "rollout_wall_ns": wall_ns, "prediction_sha256": digest,
              "step_gpu_stream_ms": [a.elapsed_time(c) for a, _, c in events],
              "motion_gpu_stream_ms": [b.elapsed_time(c) for _, b, c in events]}
    return timing, {"position": pos, "action": action, "logged_model_input_validity": valid}


def batch_from_log(raw, device):
    return utils.batch_data(utils.numpy_to_torch(raw, device=device))


def completed_event_capture(recorder, expected):
    observed = recorder.steps
    if len(observed) != MOTION_STEPS or not recorder.attention or not recorder.decoder_calls:
        raise ValueError("Incomplete replay instrumentation")
    for actual, source in zip(observed, expected):
        if (actual["step"] != source["step"] or actual["active_agents"] != source["motion_input_agents"]
                or actual["new_agent_ids"] != sorted(source["input_enter_ids"])
                or actual["retired_agent_ids"] != sorted(source["input_exit_ids"])):
            raise ValueError(f"Observed model inputs did not match recorded events at step {source['step']}")


def collect_activity(model, dataset, device, targets, output):
    project = Path(__file__).resolve().parents[1]
    names = list(dataset.data_mapping)
    cases = json.loads(targets.read_text())["cases"]
    rows = []
    for case in cases:
        path = project / case["source_run"] / Path(case["file"]).stem / "result.json"
        expected = json.loads(path.read_text())["t0"][0]["prediction_sha256"]
        raw = dataset.create_scene_level_data(case["file"], names.index(case["file"]))
        batch = batch_from_log(raw, device)
        replay(model, batch, device)
        captures = {step: output / f"{case['event']}-{case['scene']}-{step:02}.json" for step in (case["before"], case["after"])}
        timing, _ = replay(model, batch, device, captures=captures)
        if timing["prediction_sha256"] != expected:
            raise ValueError("Profiled replay changed the original predictions")
        measurements = []
        for step, trace in captures.items():
            events = json.loads(trace.read_text())["traceEvents"]
            kernels = [(e["ts"], e["ts"] + e["dur"]) for e in events if e.get("cat") == "kernel"]
            if not kernels:
                raise ValueError(f"GPU activity trace is empty for replay step {step}")
            measurements.append({"step": step, "gpu_kernel_count": len(kernels), "gpu_kernel_busy_us": union_duration(kernels),
                                 "trace": str(trace.name)})
        before, after = measurements
        row = {"event": case["event"], "scene": case["scene"], "source_run": case["source_run"],
               "before": before, "after": after, "same_predictions_as_pilot": True,
               "kernel_busy_change": after["gpu_kernel_busy_us"] / before["gpu_kernel_busy_us"] - 1}
        rows.append(row)
        print(json.dumps(row), flush=True)
    save_json(output / "activity_summary.json", {"scope": "GPU kernel time union within a synchronized step; work submitted by this replay process",
                                                 "cases": rows})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "cuda"), required=True)
    parser.add_argument("--stage", choices=("smoke", "pilot", "activity"), required=True)
    parser.add_argument("--shared-gpu", action="store_true")
    parser.add_argument("--targets", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    seed_replay()
    device = torch.device("cuda:0" if args.device == "cuda" else "cpu")
    if args.shared_gpu:
        torch.cuda.set_per_process_memory_fraction(.12, device=device)
    model, dataset = load_model_and_dataset(args.checkpoint, device)
    if args.stage == "activity":
        if device.type != "cuda" or args.targets is None:
            parser.error("Activity mode uses CUDA and a list of measured comparison cases")
        collect_activity(model.model, dataset, device, args.targets, args.output)
        return
    names = list(dataset.data_mapping)
    ordered = sorted(names, key=lambda n: hashlib.sha256(("phase0-scene-streamer-v1/" + n).encode()).hexdigest())
    selected = ordered[:2] if args.stage == "smoke" else ordered[2:8]
    repeats = 1 if args.stage == "smoke" else 3
    stride = model.model.motion_tokenizer.num_skipped_steps
    inputs = [{"file": name, "sha256": hashlib.sha256((dataset.data_dir / name).read_bytes()).hexdigest()} for name in selected]
    save_json(args.output / "run_config.json", {"torch": torch.__version__, "device": str(device),
              "shared_gpu_at_launch": args.shared_gpu, "checkpoint_sha256": CHECKPOINT_SHA, "seed": SEED,
              "steps": MOTION_STEPS, "logged_frames_per_step": stride, "agent_upper_bound": AGENT_UPPER_BOUND,
              "sampling": dict(model.config.SAMPLING), "trafficgen_step_interval": TG_SKIP_STEP, "repeats": repeats,
              "inputs": inputs, "input_origin": "author-bundled Waymo training snippets",
              "motion_policy": "Logged model state, IDs, action and validity injected at each step; output not fed to next step",
              "phases": "Author generator TrafficLight, TrafficGen no-agent-state, and Motion with cached decoding",
              "time_scope": "Per-step CUDA stream events include device work and queued submission gaps; CPU reset excluded"})
    if args.stage == "pilot":
        raw = dataset.create_scene_level_data(ordered[0], names.index(ordered[0]))
        replay(model.model, batch_from_log(raw, device), device)
    rows = []
    for name in selected:
        folder = args.output / Path(name).stem
        folder.mkdir()
        row = {"file": name, "status": "started"}
        try:
            raw = dataset.create_scene_level_data(name, names.index(name))
            expected = input_events(raw, stride)
            batch = batch_from_log(raw, device)
            timings = []
            for repeat in range(repeats):
                info, predicted = replay(model.model, batch, device)
                timings.append(info)
                if repeat == 0:
                    np.savez_compressed(folder / "reference_predictions.npz", **predicted)
            recorder = WorkRecorder()
            light, _ = replay(model.model, batch, device, recorder=recorder)
            completed_event_capture(recorder, expected)
            same_predictions = len({item["prediction_sha256"] for item in [*timings, light]}) == 1
            save_json(folder / "logical_work.json", recorder.result())
            save_json(folder / "logged_events.json", expected)
            row.update(status="complete", scene_id=str(raw["metadata/scenario_id"]), t0=timings, light=light,
                       same_predictions=same_predictions, decoder_calls=len(recorder.decoder_calls),
                       motion_input_entries=sum(len(item["input_enter_ids"]) for item in expected),
                       motion_input_exits=sum(len(item["input_exit_ids"]) for item in expected),
                       visible_entries=sum(len(item["visible_enter_ids"]) for item in expected),
                       visible_exits=sum(len(item["visible_exit_ids"]) for item in expected))
        except Exception as error:
            (folder / "exception.txt").write_text(traceback.format_exc())
            row.update(status="failed", error=f"{type(error).__name__}: {error}")
        rows.append(row)
        save_json(folder / "result.json", row)
        print(json.dumps({key: value for key, value in row.items() if key not in {"t0", "light"}}), flush=True)
    save_json(args.output / "summary.json", rows)
    if any(row["status"] != "complete" for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
