#!/usr/bin/env python3
"""Run the author's no-text ProSim demo path on distinct cached scenes."""

import argparse
import hashlib
import json
import os
import random
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "sources/prosim"
sys.path.insert(0, str(SOURCE))

from prosim.config.default import get_config
from prosim.core.registry import registry
from prosim.models.layers.attention_layer import AttentionLayer


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, allow_nan=False, indent=2) + "\n")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def seed_everything(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def load_dataset(validation=None):
    config = get_config(str(SOURCE / "prosim_demo/cfg/no_text.yaml"), cluster="local")
    config.defrost()
    # The author's public demo carries the processed waymo_train cache only.
    config.DATASET.SOURCE.TRAIN = ["waymo_train"]
    config.DATASET.CACHE_MAP = False
    config.DATASET.SKIP_CACHE_CHECK = True
    config.TRAIN.NUM_WORKERS = 0
    config.DATASET.USE_MOTION_TAGS = False
    config.freeze()
    data_config = get_config(str(SOURCE / "prosim_demo/cfg/waymo_demo.yaml"), cluster="local")
    data_config.defrost()
    # The author demonstrates unconditional runs. Build a native empty BatchCondition
    # without requiring the unavailable dataset of annotated motion prompts.
    data_config.PROMPT.CONDITION.TYPES = []
    data_config.DATASET.USE_MOTION_TAGS = False
    data_config.DATASET.SKIP_CACHE_CHECK = validation is None
    data_config.TRAIN.NUM_WORKERS = 0
    split = "train"
    if validation is not None:
        split = "val"
        data_config.DATASET.SOURCE.VAL = ["waymo_val"]
        data_config.DATASET.DATA_PATHS.WAYMO_VAL = str(ROOT / validation["waymo_root"])
        data_config.DATASET.CACHE_PATH = str(ROOT / validation["cache_root"])
        data_config.VAL.NUM_WORKERS = 0
    data_config.freeze()
    dataset = registry.get_dataset("prosim_imitation")(data_config, split)
    return config, data_config, dataset


def choose_scenes(dataset, scenes):
    requested = set(scenes)
    indices = {}
    for index, (file, timestep) in enumerate(dataset._data_index):
        name = Path(file).parent.name
        if name in requested:
            indices.setdefault(name, (index, int(timestep)))
    if requested - indices.keys():
        raise ValueError(f"The author demo cache has no indices for {sorted(requested - indices.keys())}")
    return [(name, *indices[name]) for name in scenes]


def capture_attention(model, records):
    current = [-1]
    handles = []
    original_step_env = model.step_env

    def step_env(scene_embs, trajectories, batch, agent_ids, timestep, all_timesteps):
        current[0] = int(timestep)
        return original_step_env(scene_embs, trajectories, batch, agent_ids, timestep, all_timesteps)

    def hook_for(module_name):
        def capture(module, args, kwargs):
            x, relation, edges = (args[i] if i < len(args) else kwargs[n]
                                  for i, n in enumerate(("x", "r", "edge_index")))
            sources, destinations = (x, x) if torch.is_tensor(x) else x
            edge_cpu = edges.detach().cpu().contiguous()
            degrees = torch.bincount(edge_cpu[1], minlength=destinations.shape[0])
            records.append({"logical_step": current[0], "operator": module_name,
                            "source_shape": list(sources.shape), "destination_shape": list(destinations.shape),
                            "edge_index_shape": list(edges.shape), "edge_count": edges.shape[1],
                            "edge_index_sha256": hashlib.sha256(edge_cpu.numpy().tobytes()).hexdigest(),
                            "destination_degree_max": int(degrees.max()) if degrees.numel() else None,
                            "relation_shape": list(relation.shape) if relation is not None else None,
                            "index_bytes": edges.numel() * edges.element_size(),
                            "attention_inner_flops": 4 * edges.shape[1] * module.num_heads * module.head_dim,
                            "dtype": str(sources.dtype)})
        return capture

    model.step_env = step_env
    for name, module in model.named_modules():
        if isinstance(module, AttentionLayer):
            handles.append(module.register_forward_pre_hook(hook_for(name), with_kwargs=True))
    return original_step_env, handles


def attention_events(model, time_ranges):
    handles = []
    for name, module in model.named_modules():
        if not isinstance(module, AttentionLayer):
            continue

        def begin(_module, _args, operator=name):
            start = torch.cuda.Event(enable_timing=True)
            stop = torch.cuda.Event(enable_timing=True)
            time_ranges.append((operator, start, stop))
            start.record()

        def end(_module, _args, _output):
            time_ranges[-1][2].record()

        handles += [module.register_forward_pre_hook(begin), module.register_forward_hook(end)]
    return handles


def rollout(model, dataset, config, name, index, timestep, seed, trace, measure_attention=False, validation_sample=None):
    seed_everything(seed)
    preprocess_start = time.perf_counter_ns()
    element = dataset[index]
    if str(element.scene_id) != name:
        raise ValueError(f"Upstream data loader substituted {element.scene_id} for {name}")
    batch = dataset.get_collate_fn()([element])
    expected_steps = round(config.DATASET.MOTION.FUTURE_SEC.TRAIN / config.DATASET.MOTION.DT)
    data_ns = time.perf_counter_ns() - preprocess_start
    records = []
    stage_ranges = []
    handles = []
    original_step_env = None
    if trace:
        original_step_env, handles = capture_attention(model, records)
    if measure_attention:
        handles.extend(attention_events(model, stage_ranges))

    try:
        torch.cuda.synchronize()
        transfer_start = time.perf_counter_ns()
        batch.to("cuda:0")
        torch.cuda.synchronize()
        transfer_end = time.perf_counter_ns()
        with torch.no_grad():
            output = model(batch, "val")["motion_pred"]
        torch.cuda.synchronize()
        inference_end = time.perf_counter_ns()
    finally:
        for handle in handles:
            handle.remove()
        if original_step_env is not None:
            model.step_env = original_step_env

    trajectories = output["rollout_trajs"]
    if not trajectories:
        raise ValueError(f"No trajectories produced for {name}")
    array = torch.stack([trajectories[key]["traj"].detach().cpu() for key in sorted(trajectories)])
    if array.shape[1] != expected_steps or not torch.isfinite(array).all():
        raise ValueError(f"Invalid trajectory horizon or values for {name}, shape={list(array.shape)}")
    materialization_end = time.perf_counter_ns()

    with torch.no_grad():
        metric = registry.get_metric("pair_traj_pred")(config).to("cuda:0")
        metric.update(batch, output)
        values = {key: float(val) if torch.isfinite(val) else None for key, val in metric.compute().items()
                  if key in ("ade", "fde", "min_ade", "min_fde", "rollout_ade")}
    result = {"scene_id": name, "timestep": timestep, "seed": seed, "split": "author_demo_waymo_train",
              "method": "prosim_no_text_unconditional", "capture": "light" if trace else "gpu_stage" if measure_attention else "t0",
              "closed_loop_steps": expected_steps, "agent_count": array.shape[0],
              "trajectory_shape": list(array.shape), "trajectory_valid": True,
              "trajectory_sha256": hashlib.sha256(array.numpy().tobytes()).hexdigest(),
              "official_pair_traj_metrics": values}
    timing = {"source_kind": "measured_h100", "time_unit": "ns", "data_preprocess": data_ns,
              "host_to_device_wall": transfer_end - transfer_start,
              "forward_complete_wall": inference_end - transfer_end,
              "warm_service_to_forward_end": data_ns + inference_end - transfer_start,
              "metrics_and_output_hash_in_timing": False}
    if validation_sample is not None:
        result.update(split="official_waymo_motion_validation", official_scenario_id=validation_sample["scenario_id"],
                      raw_valid_agent_count=validation_sample["raw_valid_agent_count"],
                      raw_lane_polyline_count=validation_sample["raw_lane_polyline_count"],
                      frozen_stratum=validation_sample["stratum"], analysis_split=validation_sample["analysis_split"])
        timing.update(output_materialization_wall=materialization_end - inference_end,
                      warm_service_full_ns=materialization_end - preprocess_start)
    if measure_attention:
        timing["attention_event_unit"] = "ms"
        timing["attention_event_scope"] = "Current GPU stream interval for each nonoverlapping AttentionLayer forward"
        timing["attention_module_intervals"] = [{"operator": name, "elapsed_ms": start.elapsed_time(stop)}
                                                for name, start, stop in stage_ranges]
    return result, timing, records, array


def read_validation(path):
    design_path = ROOT / "analysis/bmk-l3-prosim/formal_design.json"
    design = json.loads(design_path.read_text())
    manifest = json.loads(path.read_text())
    if manifest["status"] != "frozen_validation_samples" or manifest["design_sha256"] != sha256(design_path):
        raise ValueError("The Waymo validation manifest does not match the frozen design")
    samples = {row["cache_scene_name"]: row for row in manifest["samples"]}
    formal = [key for key, row in samples.items() if row["role"] == "formal"]
    warmup = [key for key in samples if key not in formal]
    expected = design["sample_selection"]
    if len(formal) != 3 * expected["per_stratum"] or len(warmup) != expected["warmup_count"]:
        raise ValueError("The manifest does not contain the designed measurement and warm-up populations")
    if len({row["scenario_id"] for row in samples.values()}) != len(samples):
        raise ValueError("Waymo validation scenarios must be unique")
    for sample in samples.values():
        if sha256(ROOT / sample["staged_file"]) != sample["staged_sha256"]:
            raise ValueError(f"Staged official Waymo scene changed: {sample['scenario_id']}")
    return design, manifest, samples, formal, warmup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenes", nargs="+")
    parser.add_argument("--seed", type=int, default=61)
    parser.add_argument("--t0-repeats", type=int, default=1)
    parser.add_argument("--warmup-scenes", nargs="*", default=())
    parser.add_argument("--gpu-stage-events", action="store_true")
    parser.add_argument("--diagnostic-deterministic", action="store_true")
    parser.add_argument("--check-data", action="store_true")
    parser.add_argument("--formal-validation-manifest", type=Path)
    args = parser.parse_args()
    validation = None
    samples = {}
    if args.formal_validation_manifest is not None:
        if args.scenes or args.warmup_scenes:
            parser.error("Use the frozen Waymo validation scene list without overrides")
        design, validation, samples, args.scenes, args.warmup_scenes = read_validation(args.formal_validation_manifest)
        args.seed, args.t0_repeats = design["seed"], design["t0_repeats"]
        args.diagnostic_deterministic = design["deterministic_algorithms_requested"]
        os.environ["CUBLAS_WORKSPACE_CONFIG"] = design["cublas_workspace_config"]
    elif args.scenes is None:
        args.scenes = ("scene_0", "scene_1", "scene_2")
    if args.t0_repeats < 1 or len(set(args.scenes)) != len(args.scenes) or set(args.scenes) & set(args.warmup_scenes):
        parser.error("Measured and warmup scenes must be distinct; request at least one T0 repeat")
    args.output.mkdir(parents=True, exist_ok=False)
    seed_everything(args.seed)
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    if args.diagnostic_deterministic:
        torch.use_deterministic_algorithms(True, warn_only=True)
    config, data_config, dataset = load_dataset(validation)
    scenes = choose_scenes(dataset, args.scenes)
    (args.output / "config.yaml").write_text(config.dump())
    (args.output / "data_config.yaml").write_text(data_config.dump())
    sample_manifest = {"scenes": scenes, "independent_scenes": len(scenes), "t0_repeats": args.t0_repeats,
                       "warmup_scenes": args.warmup_scenes, "official_waymo_validation": validation is not None}
    if validation is not None:
        sample_manifest["formal_input_manifest_sha256"] = sha256(args.formal_validation_manifest)
    save(args.output / "sample_manifest.json", sample_manifest)
    if args.check_data:
        rows = []
        for name, index, timestep in scenes:
            element = dataset[index]
            if str(element.scene_id) != name:
                raise ValueError(f"Requested {name}, loader returned {element.scene_id}")
            batch = dataset.get_collate_fn()([element])
            rows.append({"scene": name, "timestep": timestep,
                         "t_indices": batch.extras["all_t_indices"].tolist()})
        save(args.output / "cpu_data_check.json", rows)
        print(rows, flush=True)
        return

    assert torch.cuda.device_count() == 1
    checkpoint = ROOT / "checkpoints/prosim/prosim_demo_model.ckpt"
    source_manifest = ROOT / "deployment/bmk-l3-smart-prosim/PROSIM_SOURCE_AND_DEMO_SHA256SUMS"
    digest = sha256(checkpoint)
    if validation is not None and digest != design["checkpoint_sha256"]:
        raise ValueError("The checkpoint differs from the frozen Waymo validation design")
    started = time.perf_counter_ns()
    state = torch.load(checkpoint, map_location="cpu", weights_only=True)
    model_cls = registry.get_model("prosim_policy_relpe_T_step_temporal_close_loop")
    model = model_cls(config)
    missing, unexpected = model.load_state_dict(state["state_dict"], strict=False)
    if missing or any(".text_attn." not in key for key in unexpected):
        raise ValueError(f"Unexpected checkpoint mismatch. Missing={missing}, unexpected non-text="
                         f"{[key for key in unexpected if '.text_attn.' not in key]}")
    model.eval().cuda()
    torch.cuda.synchronize()
    save(args.output / "runtime.json", {"torch": torch.__version__, "cuda": torch.version.cuda,
                                       "device": torch.cuda.get_device_name(0), "dtype": str(next(model.parameters()).dtype),
                                       "checkpoint_sha256": digest, "source_manifest_sha256": sha256(source_manifest),
                                       "checkpoint_extra_text_keys": len(unexpected), "checkpoint_missing_keys": missing,
                                       "deterministic_algorithms_requested": torch.are_deterministic_algorithms_enabled(),
                                       "load_to_gpu_ns": time.perf_counter_ns() - started})
    del state

    for name, index, timestep in choose_scenes(dataset, args.warmup_scenes):
        result, timing, _, _ = rollout(model, dataset, config, name, index, timestep, args.seed, False,
                                       validation_sample=samples.get(name))
        save(args.output / "warmup" / f"{name}.json", {"result": result, "timing": timing})

    failed = False
    for name, index, timestep in scenes:
        try:
            for repeat in range(args.t0_repeats):
                first, timing0, _, reference = rollout(model, dataset, config, name, index, timestep, args.seed, False,
                                                       validation_sample=samples.get(name))
                t0_dir = args.output / name / ("t0" if repeat == 0 else f"t0-{repeat}")
                save(t0_dir / "result.json", first)
                save(t0_dir / "h100_observations/episode.json", timing0)
                np.save(t0_dir / "trajectories.npy", reference.numpy(), allow_pickle=False)
            second, timing1, records, repeated = rollout(model, dataset, config, name, index, timestep, args.seed, True,
                                                         validation_sample=samples.get(name))
            diff = float((reference - repeated).abs().max())
            second["repeat_comparison"] = {"max_absolute_difference": diff, "same_shape": reference.shape == repeated.shape,
                                           "allclose": bool(torch.allclose(reference, repeated, rtol=1e-4, atol=1e-4))}
            save(args.output / name / "light/result.json", second)
            save(args.output / name / "light/h100_observations/episode.json", timing1)
            np.save(args.output / name / "light/trajectories.npy", repeated.numpy(), allow_pickle=False)
            trace_dir = args.output / name / "light/logical_ir"
            save(trace_dir / "manifest.json", {"schema_version": "1.0", "bmk": "BMK-L3-ProSim",
                                                "run_id": str(args.output.name) + "/" + name, "input_id": name,
                                                "seed": args.seed, "checkpoint_sha256": digest,
                                                "source_manifest_sha256": sha256(source_manifest),
                                                "config_sha256": sha256(args.output / "config.yaml"),
                                                "quality_status": "native_validation_rollout" if validation is not None else "demo_rollout_validity",
                                                "coverage": "sparse attention shapes and effective edges only"})
            with (trace_dir / "attention.jsonl").open("w") as stream:
                for row in records:
                    stream.write(json.dumps(row) + "\n")
            if args.gpu_stage_events:
                stage, stage_timing, _, stage_traj = rollout(model, dataset, config, name, index, timestep,
                                                             args.seed, False, measure_attention=True,
                                                             validation_sample=samples.get(name))
                stage["same_as_t0_within_tolerance"] = bool(torch.allclose(reference, stage_traj, rtol=1e-4, atol=1e-4))
                stage["max_absolute_difference_to_last_t0"] = float((reference - stage_traj).abs().max())
                save(args.output / name / "gpu_stage/result.json", stage)
                save(args.output / name / "gpu_stage/h100_observations/episode.json", stage_timing)
                np.save(args.output / name / "gpu_stage/trajectories.npy", stage_traj.numpy(), allow_pickle=False)
            print(json.dumps({"scene_id": name, "t0": first, "light": second,
                              "service_t0_ns": timing0["warm_service_to_forward_end"],
                              "attention_calls": len(records)}), flush=True)
        except Exception as exc:
            failed = True
            save(args.output / name / "failure.json", {"scene_id": name, "reason": repr(exc),
                                                       "traceback": traceback.format_exc()})
            print(f"ProSim scene {name} failed: {exc}", file=sys.stderr, flush=True)
    if failed:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
