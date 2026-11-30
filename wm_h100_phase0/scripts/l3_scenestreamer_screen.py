#!/usr/bin/env python3
"""Run the published SceneStreamer streaming policy and capture sparse work."""

import argparse
from collections import Counter
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import random
import time
import traceback
from unittest.mock import patch

import numpy as np
import torch
from lightning.pytorch import LightningModule

from scenestreamer.dataset.dataset import SceneStreamerDataset
from scenestreamer.infer.scenestreamer_generator import SceneStreamerGenerator
from scenestreamer.infer.scenestreamer_motion import SceneStreamerTokens
from scenestreamer.models.scenestreamer_model import MultiheadAttentionLayer, SceneStreamer
from scenestreamer.utils import utils
from scenestreamer.utils.config import cfg_from_yaml_file, global_config


SOURCE = Path(utils.REPO_ROOT)
CHECKPOINT_SHA = "21e1ccb7b87a65c00920eaab776a6f4c3a3e21f5266c3192407714201a1fac8b"
SEED = 61
MOTION_STEPS = 19
AGENT_UPPER_BOUND = 128


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def shape(tensor):
    return list(tensor.shape)


def tensor_bytes(tensor):
    return tensor.numel() * tensor.element_size() if isinstance(tensor, torch.Tensor) else 0


class SceneStreamerInference(LightningModule):
    """Load the same model parameters without constructing training evaluators."""

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.model = SceneStreamer(config=config)


class WorkRecorder:
    def __init__(self):
        self.stage = "initial"
        self.step = -1
        self.attention = []
        self.steps = []
        self.decoder_calls = []
        self.calls = Counter()
        self.linear_flops = Counter()
        self.linear_operand_bytes = Counter()
        self.prior_live_ids = None

    def attention_hook(self, name):
        def hook(module, args, kwargs):
            q, k, edge_index, relation = [kwargs[key] if key in kwargs else args[i]
                                         for i, key in enumerate(("q", "k", "edge_index", "edge_features"))]
            cache = kwargs.get("cache")
            if cache is None and len(args) > 6:
                cache = args[6]
            cached_keys = 0 if cache is None else cache[0].numel() // k.shape[-1]
            edges = edge_index.shape[-1]
            self.attention.append({
                "stage": self.stage, "step": self.step, "module": name,
                "query_shape": shape(q), "key_input_shape": shape(k), "cached_keys": cached_keys,
                "edge_index_shape": shape(edge_index), "relation_shape": shape(relation) if relation is not None else None,
                "edges": edges, "heads": module.n_heads, "head_dim": module.head_dim,
                "attention_pair_flops_lower_bound": 4 * edges * module.n_heads * module.head_dim,
                "attention_input_bytes": sum(map(tensor_bytes, (q, k, edge_index, relation))),
            })
        return hook

    def linear_hook(self, module, args, output):
        data = args[0]
        self.linear_flops[self.stage] += 2 * data.numel() * module.out_features
        self.linear_operand_bytes[self.stage] += tensor_bytes(data) + tensor_bytes(module.weight) + tensor_bytes(output)

    def observe_phase(self, generator, original, stage):
        def wrapper(**kwargs):
            self.stage = stage
            self.step = generator.current_step
            self.calls[stage] += 1
            result = original(**kwargs)
            if stage == "motion":
                state = generator.step_info_dict
                valid = state["agent_valid_mask"][0].bool()
                ids = state["agent_id"][0]
                live = set(ids[valid].tolist())
                prior = self.prior_live_ids if self.prior_live_ids is not None else live
                self.steps.append({"step": self.step, "agent_slots": valid.numel(), "active_agents": len(live),
                                   "new_agent_ids": sorted(live - prior), "retired_agent_ids": sorted(prior - live)})
                self.prior_live_ids = live
            return result
        return wrapper

    def capture_decoder_call(self, tokens, original, *args, **kwargs):
        query = tokens.valid_mask[:, tokens._cache_length:]
        self.decoder_calls.append({"stage": self.stage, "step": self.step, "input_token_slots": query.shape[-1],
                                   "active_input_tokens": int(query.sum()), "cached_tokens": tokens._cache_length,
                                   "all_token_slots": tokens.seq_len})
        return original(tokens, *args, **kwargs)

    def attach(self, stack, generator):
        for name, module in generator.model.named_modules():
            if isinstance(module, MultiheadAttentionLayer):
                stack.callback(module.register_forward_pre_hook(self.attention_hook(name), with_kwargs=True).remove)
            elif isinstance(module, torch.nn.Linear):
                stack.callback(module.register_forward_hook(self.linear_hook).remove)
        original = SceneStreamerTokens.call_model_with_cache

        def call_with_cache(tokens, *args, **kwargs):
            return self.capture_decoder_call(tokens, original, *args, **kwargs)

        stack.enter_context(patch.object(SceneStreamerTokens, "call_model_with_cache", call_with_cache))
        phases = {"_step_generate_trafficlight": "traffic_light", "_step_generate_motion": "motion",
                  "_step_generate_trafficgen_with_agent_state": "initial_agent_state",
                  "_step_generate_trafficgen_no_agent_state": "trafficgen"}
        for attr, stage in phases.items():
            callback = self.observe_phase(generator, getattr(generator, attr), stage)
            stack.enter_context(patch.object(generator, attr, callback))

    def result(self):
        return {"attention": self.attention, "steps": self.steps, "calls": self.calls,
                "decoder_calls": self.decoder_calls,
                "linear_flops_by_stage": self.linear_flops, "linear_operand_bytes_by_stage": self.linear_operand_bytes}


@torch.inference_mode()
def run_scene(model, data, device, recorder=None):
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    random.seed(SEED)
    cuda = device.type == "cuda"
    t0 = time.perf_counter_ns()
    batch = utils.batch_data(utils.numpy_to_torch(deepcopy(data), device=device))
    if batch["decoder/input_action"].shape[-1] > AGENT_UPPER_BOUND:
        raise ValueError(f"Input exceeds the fixed {AGENT_UPPER_BOUND}-agent bound")
    if cuda:
        torch.cuda.synchronize()
    t1 = time.perf_counter_ns()
    generator = SceneStreamerGenerator(model=model, device=device)
    events = None
    if cuda and recorder is None:
        events = [torch.cuda.Event(enable_timing=True) for _ in range(2)]
        events[0].record()
    with ExitStack() as stack:
        if recorder is not None:
            recorder.attach(stack, generator)
        generator.reset(new_data_dict=batch)
        result = generator.generate_scenestreamer_initial_state_and_motion(num_decode_steps=MOTION_STEPS)
        if events is not None:
            events[1].record()
        if cuda:
            torch.cuda.synchronize()
    t2 = time.perf_counter_ns()
    keys = {"position": "decoder/reconstructed_position", "heading": "decoder/reconstructed_heading",
            "valid": "decoder/reconstructed_valid_mask", "action": "model/output_action"}
    arrays = {name: result[key].detach().cpu().numpy() for name, key in keys.items()}
    valid = arrays["valid"].astype(bool)
    stride = model.motion_tokenizer.num_skipped_steps
    action_valid = valid[:, ::stride][:, 1:]
    if arrays["action"].shape[1] != MOTION_STEPS or action_valid.shape[1] != MOTION_STEPS:
        raise ValueError(f"Incomplete motion rollout: {arrays['action'].shape}, {valid.shape}")
    if arrays["action"].shape[-1] > AGENT_UPPER_BOUND:
        raise ValueError("Generated output exceeded the fixed agent bound")
    if not action_valid.any(axis=-1).all():
        raise ValueError("Motion rollout has a step with no valid agent")
    if not valid.any() or not all(np.isfinite(arrays[key][valid]).all() for key in ("position", "heading")):
        raise ValueError("Generated trajectory failed its validity check")
    if recorder is not None and (len(recorder.steps) != MOTION_STEPS or not recorder.attention):
        raise ValueError("Incomplete observation of actual motion and sparse attention")
    digest = hashlib.sha256()
    for key, values in arrays.items():
        digest.update(key.encode())
        digest.update(str(values.shape).encode())
        digest.update(values.tobytes())
    info = {"input_preparation_ns": t1 - t0, "rollout_wall_ns": t2 - t1,
            "gpu_rollout_stream_ms": events[0].elapsed_time(events[1]) if events is not None else None,
            "service_with_materialization_ns": time.perf_counter_ns() - t0,
            "decoded_steps": MOTION_STEPS, "valid_trajectory_points": int(valid.sum()),
            "observed_agent_ids": int(action_valid.any(axis=1).sum()),
            "valid_motion_tokens_by_step": action_valid.sum(axis=(0, 2)).tolist(),
            "trajectory_sha256": digest.hexdigest()}
    return info, arrays


def load_model_and_dataset(checkpoint, device):
    with checkpoint.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != CHECKPOINT_SHA:
            raise ValueError("SceneStreamer checkpoint SHA-256 mismatch")
    config = cfg_from_yaml_file(SOURCE / "cfgs/scenestreamer-full-large.yaml", global_config)
    model = utils.load_from_checkpoint(checkpoint_path=str(checkpoint), cls=SceneStreamerInference, config=None,
                                       default_config=config, strict=True, map_location=torch.device("cpu"))
    model.to(device).eval()
    if model.device.type != device.type:
        raise RuntimeError(f"Expected {device.type}, got {model.device}")
    model.config.DATA.TEST_DATA_DIR = str(SOURCE / "data/20scenarios")
    model.config.DATA.USE_CACHE = False
    model.config.DATA.SAMPLE_INTERVAL_TEST = 1
    return model, SceneStreamerDataset(model.config, "test")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--device", required=True, choices=("cpu", "cuda"))
    parser.add_argument("--stage", required=True, choices=("smoke", "pilot"))
    parser.add_argument("--shared-gpu", action="store_true")
    args = parser.parse_args()
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    device = torch.device("cuda:0" if args.device == "cuda" else "cpu")
    if args.shared_gpu:
        torch.cuda.set_per_process_memory_fraction(.12, device=device)
    model, dataset = load_model_and_dataset(args.checkpoint, device)
    preprocessing_max_agents = int(model.config.PREPROCESSING.MAX_AGENTS)
    names = list(dataset.data_mapping)
    if len(names) != 20:
        raise ValueError(f"Expected the pinned 20 author scenarios, found {len(names)}")
    ordered = sorted(names, key=lambda name: hashlib.sha256(("phase0-scene-streamer-v1/" + name).encode()).hexdigest())
    selected = ordered[:2] if args.stage == "smoke" else ordered[2:8]
    repeats = 1 if args.stage == "smoke" else 2
    inputs = [{"file": name, "source_sha256": hashlib.sha256((dataset.data_dir / name).read_bytes()).hexdigest()}
              for name in selected]
    args.output.mkdir(parents=True, exist_ok=True)
    save_json(args.output / "run_config.json", {"device": str(model.device), "torch": torch.__version__,
              "cuda": torch.version.cuda, "checkpoint_sha256": CHECKPOINT_SHA, "stage": args.stage,
              "origin": "author-bundled Waymo training examples", "inputs": inputs, "seed": SEED,
              "num_decode_steps": MOTION_STEPS, "agent_upper_bound": AGENT_UPPER_BOUND,
              "checkpoint_preprocessing_max_agents": preprocessing_max_agents,
              "generation_path": "author demo initial_state_and_motion", "forced_augmentation": False,
              "path_limit": "author generation uses existing agents, disables new agent state generation after step zero, and has eviction commented out",
              "repeats": repeats, "sampling": str(model.config.SAMPLING), "cpu_threads": torch.get_num_threads(),
              "gpu_shared": args.shared_gpu, "gpu_stream_interval_includes_submission_gaps": args.device == "cuda",
              "checkpoint_load": "strict, author config merge, no parameter surgery",
              "quality_scope": "complete finite generated trajectories"})
    summary = []
    if args.stage == "pilot":
        warmup = ordered[0]
        run_scene(model.model, dataset.create_scene_level_data(warmup, names.index(warmup)), device)
    for name in selected:
        folder = args.output / Path(name).stem
        folder.mkdir(exist_ok=False)
        report = {"file": name}
        try:
            start = time.perf_counter_ns()
            raw = dataset.create_scene_level_data(name, names.index(name))
            report.update(scenario_id=str(raw["metadata/scenario_id"]), source_preprocess_ns=time.perf_counter_ns() - start)
            times = []
            report["t0"] = times
            for repeat in range(repeats):
                info, arrays = run_scene(model.model, raw, device)
                np.savez_compressed(folder / f"trajectory_{repeat}.npz", **arrays)
                times.append(info)
            recorder = WorkRecorder()
            light, _ = run_scene(model.model, raw, device, recorder)
            save_json(folder / "logical_work.json", recorder.result())
            hashes = {entry["trajectory_sha256"] for entry in [*times, light]}
            report.update(status="complete", t0=times, same_output_with_hooks=len(hashes) == 1,
                          logical_events=len(recorder.attention), motion_steps=len(recorder.steps),
                          actual_sparse_edges=sum(row["edges"] for row in recorder.attention),
                          motion_edges=sum(row["edges"] for row in recorder.attention if row["stage"] == "motion"),
                          arrivals=sum(len(row["new_agent_ids"]) for row in recorder.steps),
                          retired=sum(len(row["retired_agent_ids"]) for row in recorder.steps),
                          decoder_calls=len(recorder.decoder_calls),
                          active_agents=[row["active_agents"] for row in recorder.steps], call_counts=dict(recorder.calls))
        except Exception as error:
            (folder / "exception.txt").write_text(traceback.format_exc())
            report.update(status="failed", error=f"{type(error).__name__}: {error}")
        save_json(folder / "result.json", report)
        summary.append(report)
        print(json.dumps({k: v for k, v in report.items() if k != "t0"}), flush=True)
    save_json(args.output / "summary.json", summary)
    if any(r["status"] != "complete" for r in summary):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
