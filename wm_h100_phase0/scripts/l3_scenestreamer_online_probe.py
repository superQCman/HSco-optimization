#!/usr/bin/env python3
"""Check full-large compatibility with the author's open-population entry."""

import argparse
from copy import deepcopy
import hashlib
import inspect
from pathlib import Path
import random
import traceback

import numpy as np
import torch

from l3_scenestreamer_screen import AGENT_UPPER_BOUND, CHECKPOINT_SHA, MOTION_STEPS, SEED, load_model_and_dataset, save_json
from scenestreamer.infer.infinite import generate_scenestreamer_motion
from scenestreamer.models.gen_model import SceneStreamerModel
from scenestreamer.utils import utils


def legacy_class_compatibility(model, config):
    try:
        legacy = SceneStreamerModel(deepcopy(config))
    except Exception as error:
        return {"strict_load": False, "stage": "constructor", "error": f"{type(error).__name__}: {error}"}
    full_large = model.state_dict()
    expected = legacy.state_dict()
    missing = sorted(expected.keys() - full_large.keys())
    extra = sorted(full_large.keys() - expected.keys())
    unequal = sorted(key for key in expected.keys() & full_large.keys() if expected[key].shape != full_large[key].shape)
    try:
        legacy.load_state_dict(full_large, strict=True)
    except RuntimeError as error:
        return {"strict_load": False, "stage": "state_dict", "full_large_tensor_keys": len(full_large),
                "legacy_tensor_keys": len(expected), "missing_key_count": len(missing), "unexpected_key_count": len(extra),
                "shape_mismatch_count": len(unequal), "missing_examples": missing[:5], "unexpected_examples": extra[:5],
                "shape_mismatch_examples": [{"name": key, "legacy": list(expected[key].shape),
                                             "full_large": list(full_large[key].shape)} for key in unequal[:5]],
                "error": str(error).splitlines()[0]}
    return {"strict_load": True, "full_large_tensor_keys": len(full_large), "legacy_tensor_keys": len(expected)}


@torch.inference_mode()
def check_online(model, dataset, path, index, device):
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    random.seed(SEED)
    raw = dataset.create_scene_level_data(path, index)
    data = utils.batch_data(utils.numpy_to_torch(raw, device=device))
    row = {"file": str(path), "input_agent_slots": data["decoder/input_action"].shape[-1]}
    if row["input_agent_slots"] > AGENT_UPPER_BOUND:
        raise ValueError("The source scenario exceeds the preset agent upper bound")
    options = {"force_add": False, "num_decode_steps": MOTION_STEPS}
    if "max_agents" in inspect.signature(generate_scenestreamer_motion).parameters:
        options["max_agents"] = AGENT_UPPER_BOUND
    try:
        result = generate_scenestreamer_motion(data_dict=data, model=model, **options)
    except (AttributeError, AssertionError, KeyError, RuntimeError, TypeError, ValueError) as error:
        return {**row, "result": "failed", "error": f"{type(error).__name__}: {error}", "traceback": traceback.format_exc()}
    return {**row, "result": "rollout_returned", "valid_shape": list(result["decoder/reconstructed_valid_mask"].shape)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-revision")
    args = parser.parse_args()
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    device = torch.device("cpu")
    loaded, dataset = load_model_and_dataset(args.checkpoint, device)
    model = loaded.model
    names = list(dataset.data_mapping)
    ordered = sorted(names, key=lambda name: hashlib.sha256(("phase0-scene-streamer-v1/" + name).encode()).hexdigest())
    rows = [check_online(model, dataset, case, names.index(case), device) for case in ordered[:2]]
    parameter_keys = model.state_dict().keys()
    families = ("scene_encoder.", "motion_decoder.", "trafficgen_decoder.", "encoder.", "decoder.", "trafficgen_head.")
    summary = {"source_revision": args.source_revision, "checkpoint_sha256": CHECKPOINT_SHA,
               "fixed_policy": dict(loaded.config.SAMPLING),
               "force_add": False, "seed": SEED, "motion_steps": MOTION_STEPS, "agent_upper_bound": AGENT_UPPER_BOUND,
               "entry": "scenestreamer.infer.infinite.generate_scenestreamer_motion", "device": str(device),
               "full_large_class": type(model).__name__,
               "legacy_model_api_on_full_large": {name: hasattr(model, name) for name in
                                                    ("encode_scene", "tokenizer", "motion_decoder", "trafficgen_decoder", "decode_motion")},
               "model_tensor_key_count": len(parameter_keys),
               "model_tensor_keys_by_prefix": {prefix: sum(key.startswith(prefix) for key in parameter_keys) for prefix in families},
               "legacy_class": legacy_class_compatibility(model, loaded.config), "scenarios": rows}
    save_json(args.output / "compatibility.json", summary)
    for row in rows:
        print(row["file"], row["result"], row.get("error", ""), flush=True)
    print("Legacy model class strict load:", summary["legacy_class"], flush=True)


if __name__ == "__main__":
    main()
