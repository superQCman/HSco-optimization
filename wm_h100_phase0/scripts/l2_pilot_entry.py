#!/usr/bin/env python3
"""Run the official entry point with pilot request timing and exact WorldCache decisions."""

import functools
import inspect
import json
import os
import runpy
import time
from pathlib import Path

import torch

import cosmos_predict2.inference as upstream
from cosmos_predict2._src.predict2.inference import worldcache_utils
from fetch_tdmpc2 import sha256


WORLD_CACHE_SOURCE_SHA = "b485cb8fd6e262a40e5823365c34ef7db1bc036c591d7577489e04077c515903"
ROOT = Path(os.environ["PHASE0_L2_PILOT_DIR"])


def record_forward(module, skip, index, original_latent):
    trace = getattr(module, "phase0_forward_trace", None)
    if trace is None:
        return
    position = module.cnt
    count = len(module.blocks)
    probed = position >= int(module.worldcache_num_steps * module.worldcache_ret_ratio)
    probe = list(range(module.probe_depth)) if probed else []
    if skip:
        remaining = []
    else:
        first_remaining = module.probe_depth if module.resume_flag[index] else 0
        remaining = list(range(first_remaining, count))
    previous = next((row["generated_residual_id"] for row in reversed(trace)
                     if row["cfg_slot"] == index and row["generated_residual_id"] is not None), None)
    trace.append({"forward_index": position, "scheduler_step": position // 2, "cfg_slot": index,
                  "retention_phase": not probed, "path": "feature_reuse" if skip else "feature_recompute",
                  "probe_blocks": probe, "executed_blocks_in_order": probe + remaining,
                  "skipped_blocks": sorted(set(range(count)) - set(probe + remaining)),
                  "previous_residual_id": previous, "generated_residual_id": None if skip else f"cfg{index}:{position}",
                  "latent_shape": list(original_latent.shape), "latent_dtype": str(original_latent.dtype),
                  "latent_bytes": original_latent.numel() * original_latent.element_size()})


def install_forward_trace():
    original = worldcache_utils.worldcache_mini_train_dit_forward
    path = Path(inspect.getfile(original))
    if sha256(path) != WORLD_CACHE_SOURCE_SHA:
        raise ValueError("The official WorldCache source changed since the pilot audit")
    source = inspect.getsource(original)
    marker = "    # --- Final Layer & Unpatchify ---\n"
    if source.count(marker) != 1:
        raise ValueError("The official forward no longer has the expected trace position")
    source = source.replace(marker, "    phase0_observe_forward(self, skip_forward, current_idx, ori_x)\n" + marker)
    scope = {**vars(worldcache_utils), "phase0_observe_forward": record_forward}
    exec(compile(source, str(path), "exec"), scope)
    worldcache_utils.worldcache_mini_train_dit_forward = scope[original.__name__]


class PilotInference(upstream.Inference):
    def __init__(self, args):
        self.steps = None
        self.denoise = None
        started = time.perf_counter_ns()
        if args.worldcache_enabled:
            install_forward_trace()
        super().__init__(args)
        torch.cuda.synchronize()
        (ROOT / "pilot_cold_initialization.json").write_text(json.dumps({"initialization_wall_ns": time.perf_counter_ns() - started}) + "\n")
        self.worldcache_network = self.pipe.model.net if args.worldcache_enabled else None
        if self.worldcache_network is not None:
            self.worldcache_network.phase0_forward_trace = None
        model = self.pipe.model
        name = "generate_samples_from_batch_lora" if model.config.use_lora else "generate_samples_from_batch"
        original = getattr(model, name)

        @functools.wraps(original)
        def measure_denoising(*args, **kwargs):
            torch.cuda.synchronize()
            start = time.perf_counter_ns()
            value = original(*args, **kwargs)
            torch.cuda.synchronize()
            self.denoise = time.perf_counter_ns() - start
            return value

        setattr(model, name, measure_denoising)

    def _generate_sample(self, sample, output_dir):
        self.denoise = None
        self.steps = [] if self.worldcache_network is not None else None
        if self.worldcache_network is not None:
            self.worldcache_network.phase0_forward_trace = self.steps
        torch.cuda.synchronize()
        started = time.perf_counter_ns()
        success = False
        try:
            result = super()._generate_sample(sample, output_dir)
            torch.cuda.synchronize()
            success = result is not None
            return result
        finally:
            with (ROOT / "pilot_requests.jsonl").open("a") as file:
                file.write(json.dumps({"scene": sample.name, "success": success, "seed": sample.seed,
                                       "e2e_wall_ns": time.perf_counter_ns() - started,
                                       "denoise_wall_ns": self.denoise, "worldcache_forwards": self.steps}) + "\n")
            if self.worldcache_network is not None:
                self.worldcache_network.phase0_forward_trace = None


if __name__ == "__main__":
    upstream.Inference = PilotInference
    runpy.run_path("examples/inference.py", run_name="__main__")
