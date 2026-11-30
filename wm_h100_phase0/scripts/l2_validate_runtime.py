#!/usr/bin/env python3
"""Check the actual H100 libraries and the official L2 CLI before loading weights."""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import tyro

from cosmos_predict2.config import InferenceArguments


def validate_parser():
    spec = importlib.util.spec_from_file_location("phase0_cosmos_entry", "examples/inference.py")
    entry = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = entry
    spec.loader.exec_module(entry)
    common = [
        "-i", "assets/base/bus_terminal.json", "assets/base/robot_welding.json",
        "-o", "/tmp/phase0-cosmos-parser-check", "--inference-type", "image2world", "--model", "2B/post-trained",
        "--resolution", "704,1280", "--num-output-frames", "77", "--num-steps", "35", "--seed", "0",
        "--guidance", "7", "--no-disable-guardrails", "--no-keep-going",
    ]
    worldcache = ["--worldcache-enabled", "--worldcache-num-steps", "35", "--worldcache-motion-sensitivity", "2.0",
                  "--worldcache-flow-enabled", "--worldcache-flow-scale", "2.0", "--worldcache-osi-enabled",
                  "--worldcache-saliency-enabled", "--worldcache-saliency-weight", "1.0", "--worldcache-dynamic-decay"]
    checks = {}
    for name, flags in (("baseline", []), ("worldcache", worldcache)):
        parsed = tyro.cli(entry.Args, args=common + flags, config=(tyro.conf.OmitArgPrefixes,))
        if parsed.setup.disable_guardrails or parsed.setup.worldcache_enabled != (name == "worldcache"):
            raise ValueError(f"Incorrect guardrail or WorldCache setting for {name}")
        samples = InferenceArguments.from_files(parsed.input_files, overrides=parsed.overrides)
        if [sample.name for sample in samples] != ["bus_terminal", "robot_welding"]:
            raise ValueError("Unexpected author input sequence after official CLI parsing")
        checks[name] = {"args": common + flags,
                        "resolved_samples": [sample.model_dump(mode="json") for sample in samples]}
    return checks


def validate_h100():
    import flash_attn
    import natten
    import torch
    import transformer_engine
    import transformer_engine.pytorch

    if torch.cuda.device_count() != 1 or "H100" not in torch.cuda.get_device_name(0):
        raise RuntimeError("The runtime check requires one H100 GPU")
    with torch.inference_mode():
        values = torch.randn(1, 32, 4, 64, dtype=torch.bfloat16, device="cuda")
        output = flash_attn.flash_attn_func(values, values, values, dropout_p=0.0)
        torch.cuda.synchronize()
        if output.shape != values.shape or not torch.isfinite(output).all().item():
            raise ValueError("The installed CUDA FlashAttention failed a BF16 tensor check")
        compiled = torch.compile(lambda x: x.sin() + x, fullgraph=True, mode="reduce-overhead")
        expected = values.sin() + values
        for _ in range(2):
            torch.testing.assert_close(compiled(values), expected)
    return {
        "device": torch.cuda.get_device_name(0), "torch": torch.__version__, "cuda": torch.version.cuda,
        "cuda_bf16_flashattention_passed": True,
        "torchinductor_cuda_compilation_passed": True,
        "flash_attn": flash_attn.__version__, "natten": natten.__version__,
        "transformer_engine": transformer_engine.__version__,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--parser-only", action="store_true")
    args = parser.parse_args()
    result = {"source_kind": "official_cli_validation" if args.parser_only else "measured_h100_runtime_and_official_cli_validation",
              "real_video_inference": False, "official_parser": validate_parser()}
    if not args.parser_only:
        result.update(validate_h100())
    args.destination.write_text(json.dumps(result, indent=2) + "\n")
    print("Both official inference argument groups passed", flush=True)


if __name__ == "__main__":
    main()
