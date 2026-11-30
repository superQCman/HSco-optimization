#!/usr/bin/env python3
"""Run fixed WorldParticle fancy_fluid validation windows with the author model."""

import argparse
from contextlib import ExitStack, nullcontext
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import time
import traceback

import numpy as np
import torch
import yaml

from TrajDataset import load_npz_sample_by_data, uses_force_position_override
from models.continuous_conv import ContinuousConv
from models.cross_attn_feat import CrossAttentionWeightedPoswithFeature
from models.layers.attention import ATTN, MultiHeadAttention, MultiHeadAttentionWithTOME
from trajectory_model import TrajectoryModel

from l1_timeline_analysis import union_duration


CHECKPOINT_SHA = "1dce523ef994b6ca80d3cd9de7572de117c1c87ba36d51bf5fcf913be24938d9"
WINDOW_STARTS = (0, 120, 300)
PILOT_STEPS = 8


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def hash_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def size_bytes(tensor):
    return tensor.numel() * tensor.element_size()


class WorkRecorder:
    def __init__(self, backend):
        self.backend = backend
        self.step = 0
        self.events = []

    def convolution(self, module, name):
        data = module._conv_values
        edges = data["neighbors_index"].numel()
        return {"module": name, "kind": "continuous_conv", "edges": edges,
                "input_features": list(data["inp_features"].shape), "queries": list(data["out_positions"].shape),
                "edge_index": list(data["neighbors_index"].shape), "weights": list(module.kernel.shape),
                "channel_pair_flops": 2 * edges * module.in_channels * module.filters,
                "operand_bytes": sum(size_bytes(value) for value in data.values() if torch.is_tensor(value))}

    def attention(self, module, name, args, kwargs):
        merging = isinstance(module, MultiHeadAttentionWithTOME)
        query_key = "query" if merging else "q"
        q = kwargs[query_key] if query_key in kwargs else args[0]
        k = q if merging else (kwargs["k"] if "k" in kwargs else args[1])
        mask = kwargs.get("src_key_padding_mask")
        backend = "sdpa" if kwargs.get("force_sdpa", False) else self.backend
        batch, nq, width = q.shape
        nk = k.shape[1]
        valid_keys = [nk] * batch if mask is None else mask.sum(dim=-1).tolist()
        valid_queries = valid_keys if merging or getattr(module, "is_self_attn", False) else [nq] * batch
        pairs = sum(a * b for a, b in zip(valid_queries, valid_keys)) if backend == "flash_attn" else batch * nq * nk
        return {"module": name, "kind": "attention", "backend": backend, "q_shape": list(q.shape),
                "k_shape": list(k.shape), "q_live": valid_queries, "k_live": valid_keys, "heads": module.num_heads,
                "logical_attention_pairs": pairs, "qk_and_weighted_value_flops": 4 * pairs * width}

    def hook(self, name):
        def record(module, args, kwargs, output):
            if isinstance(module, ContinuousConv):
                values = self.convolution(module, name)
            elif isinstance(module, CrossAttentionWeightedPoswithFeature):
                features, positions = output
                values = {"module": name, "kind": "super_tokens", "count": features.shape[1],
                          "feature_shape": list(features.shape), "position_shape": list(positions.shape)}
            else:
                values = self.attention(module, name, args, kwargs)
            self.events.append({"step": self.step, **values})
        return record

    def attach(self, model, stack):
        types = (ContinuousConv, CrossAttentionWeightedPoswithFeature, MultiHeadAttention, MultiHeadAttentionWithTOME)
        for name, module in model.named_modules():
            if isinstance(module, types):
                hook = module.register_forward_hook(self.hook(name), with_kwargs=True)
                stack.callback(hook.remove)


@torch.inference_mode()
def rollout(model, sample, start, steps, device, work=None):
    cuda = device.type == "cuda"
    torch.manual_seed(model.cfg["seed"])
    pos = sample["positions"][start].to(device)
    vel = sample["velocities"][start].to(device)
    keys = ("feats", "box", "box_feats", "topology_neighbors_index", "topology_neighbors_row_splits", "force_traj")
    inputs = {key: sample[key].to(device) if sample[key] is not None else None for key in keys}
    trajectories = []
    timings = []
    if cuda:
        torch.cuda.synchronize()
    start_wall = time.perf_counter_ns()
    with ExitStack() as stack:
        if work:
            work.attach(model, stack)
        for step in range(steps):
            if work:
                work.step = step
            force = inputs["force_traj"]
            if force is not None:
                force = force[start + step]
            if cuda and work is None:
                begin, end = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
                begin.record()
                timings.append((begin, end))
            with torch.autocast(device_type="cuda", dtype=torch.bfloat16) if cuda else nullcontext():
                pos, vel = model(pos.float(), vel.float(), inputs["feats"], inputs["box"], inputs["box_feats"],
                                 topology_neighbors_index=inputs["topology_neighbors_index"],
                                 topology_neighbors_row_splits=inputs["topology_neighbors_row_splits"],
                                 external_force=force)
            if cuda and work is None:
                end.record()
            trajectories.append((pos, vel))
        if cuda:
            torch.cuda.synchronize()
    wall_ns = time.perf_counter_ns() - start_wall
    pred_pos = torch.stack([x[0] for x in trajectories]).float().cpu()
    pred_vel = torch.stack([x[1] for x in trajectories]).float().cpu()
    target = sample["positions"][start + 1:start + steps + 1]
    if pred_pos.shape != target.shape or not torch.isfinite(pred_pos).all() or not torch.isfinite(pred_vel).all():
        raise ValueError("Incomplete or nonfinite particle trajectory")
    report = {"rollout_wall_ns": wall_ns, "gpu_stream_ms_by_step": [a.elapsed_time(b) for a, b in timings],
              "particles": pred_pos.shape[1], "steps": steps,
              "position_rmse_by_step": (pred_pos - target).square().mean(dim=(1, 2)).sqrt().tolist(),
              "trajectory_sha256": hashlib.sha256(pred_pos.numpy().tobytes() + pred_vel.numpy().tobytes()).hexdigest()}
    return report, pred_pos.numpy(), pred_vel.numpy()


def canonicalize_neighbor_order(module, args, kwargs):
    neighbors = kwargs["neighbors_index"]
    splits = kwargs["neighbors_row_splits"]
    queries = torch.repeat_interleave(torch.arange(splits.numel() - 1, device=neighbors.device),
                                      splits.diff().to(neighbors.device), output_size=neighbors.numel())
    order = (queries * args[1].shape[0] + neighbors).argsort()
    output = {**kwargs, "neighbors_index": neighbors[order]}
    if kwargs["neighbors_importance"].numel():
        output["neighbors_importance"] = kwargs["neighbors_importance"][order]
    return args, output


def check_same_input_convolution(model, sample, device, output, canonical_neighbors):
    observations = []
    trajectories = []
    for _ in range(2):
        captured = {}

        def hook(name):
            def observe(module, args, values):
                data = module._conv_values
                captured[name] = {"indices": data["neighbors_index"].cpu().numpy().copy(),
                                  "row_splits": data["neighbors_row_splits"].cpu().numpy().copy(),
                                  "queries": data["out_positions"].float().cpu().numpy().copy(),
                                  "features": values.float().cpu().numpy().copy()}
            return observe

        with ExitStack() as stack:
            for name, module in model.named_modules():
                if isinstance(module, ContinuousConv):
                    if canonical_neighbors:
                        stack.callback(module.register_forward_pre_hook(canonicalize_neighbor_order, with_kwargs=True).remove)
                    stack.callback(module.register_forward_hook(hook(name)).remove)
            _, position, velocity = rollout(model, sample, 0, 1, device)
        observations.append(captured)
        trajectories.append((position, velocity))
    rows = []
    for name, first in observations[0].items():
        second = observations[1][name]
        def canonical(row):
            queries = np.repeat(np.arange(len(row["row_splits"]) - 1), np.diff(row["row_splits"]))
            return row["indices"][np.lexsort((row["indices"], queries))]
        rows.append({"module": name, "edges": [len(first["indices"]), len(second["indices"])],
                     "same_query_positions": bool(np.array_equal(first["queries"], second["queries"])),
                     "same_neighbor_sets": bool(np.array_equal(first["row_splits"], second["row_splits"]) and
                                                np.array_equal(canonical(first), canonical(second))),
                     "same_neighbor_index_order": bool(np.array_equal(first["indices"], second["indices"])),
                     "max_abs_conv_feature_difference": float(np.max(np.abs(first["features"] - second["features"])))})
    trajectory_differences = {key: float(np.max(np.abs(a - b))) for key, a, b in
                              zip(("position", "velocity"), trajectories[0], trajectories[1])}
    save_json(output / "repeatability_diagnostic.json", {"scope": "Two one-step calls at the same initial state; timing excluded.",
                                                        "canonical_neighbor_order": canonical_neighbors,
                                                        "torch_deterministic_algorithms": torch.are_deterministic_algorithms_enabled(),
                                                        "attention_backend": ATTN,
                                                        "modules": rows, "trajectory_max_abs_difference": trajectory_differences})
    print(rows, flush=True)


def capture_gpu_activity(model, samples, device, output, pilot):
    candidates = []
    for trial in json.loads((pilot / "summary.json").read_text()):
        if trial["status"] != "complete":
            continue
        scene, start = trial["scene"], trial["start_frame"]
        folder = pilot / f"{scene}-{start:03}"
        work = json.loads((folder / "logical_work.json").read_text())
        edges = sum(event["edges"] for event in work if event["kind"] == "continuous_conv")
        candidates.append((edges, scene, start, folder))
    rows = []
    for case, (edges, scene, start, folder) in zip(("low", "high"), (min(candidates), max(candidates))):
        rollout(model, samples[scene], start, PILOT_STEPS, device)
        trace = output / f"{case}_activity.json"
        with torch.profiler.profile(activities=(torch.profiler.ProfilerActivity.CPU, torch.profiler.ProfilerActivity.CUDA)) as capture:
            with torch.profiler.record_function("phase0_worldparticle_rollout"):
                _, pos, vel = rollout(model, samples[scene], start, PILOT_STEPS, device)
        capture.export_chrome_trace(str(trace))
        events = json.loads(trace.read_text())["traceEvents"]
        kernels = [(event["ts"], event["ts"] + event["dur"]) for event in events if event.get("cat") == "kernel"]
        if not kernels:
            raise ValueError("No GPU kernels in the selected particle window")
        with np.load(folder / "trajectory_0.npz") as original:
            row = {"case": case, "scene": scene, "start_frame": start, "steps": PILOT_STEPS,
                   "pilot_edges": edges, "gpu_kernel_count": len(kernels), "gpu_kernel_union_us": union_duration(kernels),
                   "max_profile_t0_position_difference": float(np.max(np.abs(pos - original["position"]))),
                   "max_profile_t0_velocity_difference": float(np.max(np.abs(vel - original["velocity"])))}
        rows.append(row)
    save_json(output / "probe_summary.json", {"attention_backend": ATTN, "kernel_busy_ratio": rows[1]["gpu_kernel_union_us"] / rows[0]["gpu_kernel_union_us"],
                                             "cases": rows})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--asset-plan", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--stage", required=True, choices=("smoke", "pilot", "repeatability", "activity"))
    parser.add_argument("--device", required=True, choices=("cpu", "cuda"))
    parser.add_argument("--shared-gpu", action="store_true")
    parser.add_argument("--sdpa-diagnostic", action="store_true")
    parser.add_argument("--canonical-neighbors", action="store_true")
    parser.add_argument("--deterministic-ops", action="store_true")
    parser.add_argument("--reference-pilot", type=Path)
    args = parser.parse_args()
    config = yaml.safe_load((args.assets / "fancy_fluid/checkpoint/config.yaml").read_text())
    if config["data"] != "fancy_fluid" or uses_force_position_override(config["data"]):
        raise ValueError("Expected the author's unmodified fancy_fluid configuration")
    device = torch.device("cuda:0" if args.device == "cuda" else "cpu")
    backend = ATTN
    expected = "sdpa" if args.device == "cpu" or args.sdpa_diagnostic else "flash_attn"
    if backend != expected or (device.type == "cuda" and not torch.cuda.is_available()):
        raise ValueError(f"Unavailable requested runtime: {device} and {expected}; author selected {backend}")
    if args.deterministic_ops:
        if args.stage != "repeatability":
            parser.error("Deterministic algorithms are enabled only for the repeatability diagnostic")
        torch.use_deterministic_algorithms(True)
    if args.shared_gpu:
        torch.cuda.set_per_process_memory_fraction(.18, device=device)
    if args.stage == "activity":
        if device.type != "cuda" or not args.reference_pilot:
            parser.error("GPU activity requires CUDA and the completed pilot")
        reference = json.loads((args.reference_pilot / "run_config.json").read_text())
        if (reference["attention_backend"] != backend or reference["checkpoint_sha256"] != CHECKPOINT_SHA
                or reference["steps"] != PILOT_STEPS):
            raise ValueError("The reference pilot must share the selected runtime, weights and window length")
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.manual_seed(config["seed"])
    plan = json.loads(args.asset_plan.read_text())
    chosen = plan["validation_ids"] if args.stage in {"pilot", "activity"} else plan["validation_ids"][:1]
    fp_by_path = {item["path"]: item["sha256"] for item in plan["files"]}
    root = args.assets / "fancy_fluid/dataset"
    if set(chosen) - set((root / "validation.txt").read_text().split()) or set(chosen) & set((root / "train.txt").read_text().split()):
        raise ValueError("The frozen scenes must be in the author validation split")
    samples = {}
    for scene in chosen:
        rel = f"fancy_fluid/dataset/{scene}/{scene}.npz"
        if hash_file(args.assets / rel) != fp_by_path[rel]:
            raise ValueError(f"Scene {scene} failed SHA-256")
        samples[scene] = load_npz_sample_by_data(config["data"], args.assets / rel,
                                                frame_start=config["frame_start"], frame_end=config["frame_end"])
    first = samples[chosen[0]]
    config.update(data_folder=str(root), resolved_other_feats_channels=first["feats"].shape[-1],
                  resolved_obstacle_feats_channels=first["box_feats"].shape[-1])
    checkpoint = args.assets / "fancy_fluid/checkpoint/final.ckpt"
    if hash_file(checkpoint) != CHECKPOINT_SHA:
        raise ValueError("Checkpoint failed author SHA-256")
    model = TrajectoryModel(config)
    checkpoint_data = torch.load(str(checkpoint), map_location="cpu", weights_only=True, mmap=True)
    state = {name.removeprefix("model."): value for name, value in checkpoint_data["state_dict"].items() if name.startswith("model.")}
    model.model.load_state_dict(state, strict=True)
    del checkpoint_data, state
    model.to(device).eval()
    if args.stage == "repeatability":
        check_same_input_convolution(model, first, device, args.output, args.canonical_neighbors)
        return
    if args.stage == "activity":
        capture_gpu_activity(model, samples, device, args.output, args.reference_pilot)
        return
    starts = WINDOW_STARTS if args.stage == "pilot" else (WINDOW_STARTS[0], WINDOW_STARTS[-1])
    steps = PILOT_STEPS if args.stage == "pilot" else 2
    repeats = 2 if args.stage == "pilot" else 1
    save_json(args.output / "run_config.json", {"device": args.device, "attention_backend": backend,
              "torch": torch.__version__, "cuda": torch.version.cuda, "open3d": version("open3d"),
              "flash_attn": version("flash-attn") if backend == "flash_attn" else None,
              "config": config, "model_parameters": sum(p.numel() for p in model.parameters()),
              "checkpoint_sha256": CHECKPOINT_SHA, "scene_ids": chosen, "starts": starts, "steps": steps, "repeats": repeats,
              "gpu_shared": args.shared_gpu, "sdpa_diagnostic": args.sdpa_diagnostic})
    if args.stage == "pilot":
        rollout(model, first, 0, steps, device)
    reports = []
    for scene, sample in samples.items():
        for start in starts:
            folder = args.output / f"{scene}-{start:03}"
            folder.mkdir(exist_ok=False)
            report = {"scene": scene, "start_frame": start, "t0": []}
            try:
                t0_outputs = []
                for repeat in range(repeats):
                    info, pos, vel = rollout(model, sample, start, steps, device)
                    np.savez_compressed(folder / f"trajectory_{repeat}.npz", position=pos, velocity=vel)
                    report["t0"].append(info)
                    t0_outputs.append((pos, vel))
                work = WorkRecorder(backend)
                light, light_pos, light_vel = rollout(model, sample, start, steps, device, work)
                save_json(folder / "logical_work.json", work.events)
                hashes = {entry["trajectory_sha256"] for entry in [*report["t0"], light]}
                max_pos_diff = float(max(np.max(np.abs(pos - light_pos)) for pos, _ in t0_outputs))
                max_vel_diff = float(max(np.max(np.abs(vel - light_vel)) for _, vel in t0_outputs))
                report.update(status="complete", same_output_with_hooks=len(hashes) == 1,
                              hook_output_max_abs_position_difference=max_pos_diff,
                              hook_output_max_abs_velocity_difference=max_vel_diff,
                              hook_output_within_tolerance=max_pos_diff <= 1e-5 and max_vel_diff <= 1e-4,
                              continuous_conv_calls=sum(e["kind"] == "continuous_conv" for e in work.events),
                              attention_calls=sum(e["kind"] == "attention" for e in work.events))
            except Exception as error:
                (folder / "exception.txt").write_text(traceback.format_exc())
                report.update(status="failed", error=f"{type(error).__name__}: {error}")
            save_json(folder / "result.json", report)
            reports.append(report)
            print(json.dumps(report), flush=True)
    save_json(args.output / "summary.json", reports)
    if any(report["status"] != "complete" for report in reports):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
