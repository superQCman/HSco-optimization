"""Requalify two SRAM profiles with a shared FP32 arithmetic partition."""
import argparse
from collections import Counter
import hashlib
import importlib.metadata
import json
from pathlib import Path
import resource
import sys
import time

import torch

from capture_td import (
    ROOT, RUN, OperatorCapture, TiledReference, TDMPC2, compare, dtype, episode_config,
    load_cfg, make_env, physics_state, run_prefix, scalar, set_seed, sha, tensors,
    write_json, write_rows,
)
from mapping import arithmetic_layout, digest
from signatures import rollout_digest, update_operator


def read(path):
    return json.loads(path.read_bytes())


def view(tensor):
    return {
        "shape": list(tensor.shape), "stride": list(tensor.stride()),
        "storage_offset_elements": tensor.storage_offset(), "dtype": dtype(tensor),
    }


def step_state(controller, env):
    objects = {
        "plan": controller.action_plan, "latent": controller.last_z,
        "previous_action": controller.last_action, "warm_mean": controller.agent._prev_mean,
        "cpu_rng": torch.get_rng_state(), "cuda_rng": torch.cuda.get_rng_state(),
    }
    objects.update({f"nominal_{i}": item for i, item in enumerate(controller.nominal)})
    state = {
        key: hashlib.sha256(value.detach().cpu().contiguous().numpy().tobytes()).hexdigest()
        for key, value in objects.items()
    }
    state["mujoCo_state_sha256"] = digest(physics_state(env))
    state["deviation_history_sha256"] = digest(list(controller.deviations))
    state["sensitivity_history_sha256"] = digest(list(controller.sensitivities))
    return state


class CommonFP32Reference(TiledReference):
    def __init__(self, effective, quality):
        super().__init__(effective, quality)
        self.layout_cache = {}
        self.macro_count = 0
        self.step_hash = hashlib.sha256()
        self.step_calls = 0

    def reference_blocks(self, spec):
        if spec not in self.layout_cache:
            self.layout_cache[spec] = arithmetic_layout(spec, self.config["hardware"], self.config["policy"])
        macro_count, subtiles = self.layout_cache[spec]
        self.macro_count += macro_count
        return subtiles

    def __torch_dispatch__(self, func, types, args=(), kwargs=None):
        kwargs = kwargs or {}
        name = str(func)
        inputs = [view(t) for t in tensors((args, kwargs))]
        values = {field.name: args[i] if i < len(args) else kwargs[field.name]
                  for i, field in enumerate(func._schema.arguments)
                  if i < len(args) or field.name in kwargs}
        params = {key: scalar(value) for key, value in values.items() if not list(tensors(value))}
        indexes = []
        if name in {"aten.index.Tensor", "aten.index_select.default", "aten.gather.default"}:
            for item in list(tensors(args))[1:]:
                if dtype(item) in {"int64", "int32", "bool"}:
                    indexes.append({"shape": list(item.shape), "values": item.detach().cpu().tolist()
                                    if item.numel() <= 1024 else None})
        output = super().__torch_dispatch__(func, types, args, kwargs)
        update_operator(self.step_hash, name, inputs, [view(t) for t in tensors(output)], params, indexes)
        self.step_calls += 1
        return output

    def observe(self, controller, env):
        record = {"operator_sha256": self.step_hash.hexdigest(), "aten_calls": self.step_calls,
                  "controller_state_sha256": step_state(controller, env)}
        self.step_hash = hashlib.sha256()
        self.step_calls = 0
        return record

    def counts(self):
        return {"gemm_comparisons": self.count, "macro_block_count": self.macro_count,
                "arithmetic_subtile_count": self.block_count, "gemms_out_of_tolerance": dict(self.failures),
                "max_gemm_abs_diff": self.max_error, "reference_fallback_calls": dict(self.fallback_ops)}


class PairedOperatorCapture(OperatorCapture):
    def __init__(self, agent, reference):
        super().__init__(agent)
        self.reference = reference

    def execute(self, func, args, kwargs):
        # Run within the dispatcher callback so product subtiles stay below the logical ATen boundary.
        return self.reference.__torch_dispatch__(func, (), args, kwargs)


def compare_passes(base, other, rtol, atol):
    report = compare(base, other, rtol, atol)
    state_differences = []
    operator_differences = []
    monitor_differences = []
    for old, new in zip(base["steps"], other["steps"]):
        old_check, new_check = old["reference_checks"], new["reference_checks"]
        if old_check["controller_state_sha256"] != new_check["controller_state_sha256"]:
            state_differences.append(old["step"])
        if any(old_check[key] != new_check[key] for key in ("operator_sha256", "aten_calls")):
            operator_differences.append(old["step"])
        if any(old[key] != new[key] for key in ("deviation", "sensitivity", "threshold")):
            monitor_differences.append(old["step"])
    base_digest, other_digest = (rollout_digest(x["steps"]) for x in (base, other))
    report.update({"bitwise_rollout_match": base_digest == other_digest,
                   "base_rollout_sha256": base_digest, "compared_rollout_sha256": other_digest,
                   "state_differences": state_differences, "operator_differences": operator_differences,
                   "monitor_differences": monitor_differences})
    report["pass"] &= not (state_differences or operator_differences or monitor_differences)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    total_started = time.perf_counter()
    case = read(RUN / "configs/TD_SCENARIO.json")
    budget = read(RUN / "configs/BUDGET_LOCK.json")["P2"]
    assert case["steps"] == budget["window_steps"]["past_last"]
    assert case["scene_id"] == budget["scene_id"] and budget["passes_per_launch"] == 3
    cfgs = {name: read(RUN / "configs" / f"effective_{name}.json") for name in ("A", "B")}
    for candidate in cfgs.values():
        effective = candidate["effective"]
        assert digest(effective) == candidate["effective_config_hash"] and effective["scenario"] == case
    checkpoint = ROOT / case["checkpoint"]
    assert sha(checkpoint) == case["checkpoint_sha256"]
    assert torch.cuda.device_count() == 1
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.use_deterministic_algorithms(True)
    set_seed(case["seed"])
    cfg = load_cfg(case["task"], checkpoint, case["planner"]["compile"])
    cfg.seed = case["seed"]
    make_env(cfg)
    agent = TDMPC2(cfg)
    agent.load(torch.load(checkpoint, map_location="cpu", weights_only=True))
    effective = episode_config(agent, argparse.Namespace(task=case["task"], **case["controller"]),
                               case["seed"], "adarep")
    for key, value in case["planner"].items():
        reported = effective["planner_eval_mode" if key == "eval_mode" else key]
        assert reported == value, (key, reported, value)
    effective["source_runtime"] = {
        "device": torch.cuda.get_device_name(0), "torch": torch.__version__, "cuda": torch.version.cuda,
        "tf32_matmul": torch.backends.cuda.matmul.allow_tf32, "deterministic": True,
        "dm_control": importlib.metadata.version("dm-control"), "mujoco": importlib.metadata.version("mujoco"),
        "arithmetic": case["reference_arithmetic"]["id"],
    }
    write_json(args.output / "reference_config.json", effective)

    results = {}
    modes = {}
    for label, name, filename in (("A_light", "A", "t0.json"),
                                  ("A_capture", "A", "trace.json"),
                                  ("B_light", "B", "B_rollout.json")):
        mode = CommonFP32Reference(cfgs[name]["effective"], case["quality"])
        modes[label] = mode
        collector = PairedOperatorCapture(agent, mode) if label == "A_capture" else None
        print("rollout_started", label, "steps", case["steps"], flush=True)
        if collector is None:
            outcome = run_prefix(agent, cfg, case, tiled=mode, step_observer=mode.observe)
        else:
            outcome = run_prefix(agent, cfg, case, capture=collector, step_observer=mode.observe)
            write_json(args.output / "objects.json", collector.objects)
            write_rows(args.output / "aten_calls.jsonl", collector.rows)
            write_rows(args.output / "model_calls.jsonl", collector.calls)
            operator_events = len(collector.rows)
            model_calls = dict(Counter(row["method"] for row in collector.calls))
            del collector
        write_json(args.output / filename, outcome)
        results[label] = outcome
        print("rollout_completed", label, json.dumps({
            "paths": outcome["reason_counts"], "source_wall_s": outcome["closed_loop_source_wall_s"],
            "gemm_comparisons": mode.count, "physical_macroblocks": mode.macro_count,
            "arithmetic_subtiles": mode.block_count,
        }, sort_keys=True), flush=True)

    baseline, captured, candidate_b = (results[key] for key in ("A_light", "A_capture", "B_light"))
    paired = compare_passes(baseline, captured, 0., 0.)
    paired["pass"] &= paired["bitwise_rollout_match"]
    paired["monitor_fields_exact"] = not paired["monitor_differences"]
    paired["source_only_wall_s"] = {label: out["closed_loop_source_wall_s"] for label, out in results.items()}
    paired["reason_counts"] = captured["reason_counts"]
    paired["operator_events"] = operator_events
    paired["model_calls"] = model_calls
    write_json(args.output / "paired.json", paired)
    proof = {}
    trace_sha = sha(args.output / "trace.json")
    for name, mode_label, rollout, path in (
        ("A", "A_light", baseline, "t0.json"), ("B", "B_light", candidate_b, "B_rollout.json"),
    ):
        evidence = compare_passes(captured, rollout, case["quality"]["rollout_rtol"], case["quality"]["rollout_atol"])
        evidence.update(modes[mode_label].counts())
        evidence["effective_config_hash"] = cfgs[name]["effective_config_hash"]
        evidence["captured_source_sha256"] = trace_sha
        evidence["candidate_rollout_file"] = path
        evidence["candidate_rollout_sha256"] = sha(args.output / path)
        evidence["passed_all_local_gemm_checks"] = bool(evidence["gemm_comparisons"]) and not evidence["gemms_out_of_tolerance"]
        evidence["passed_capture_control"] = paired["pass"] and not modes["A_capture"].failures
        evidence["pass"] &= evidence["passed_all_local_gemm_checks"] and evidence["passed_capture_control"]
        proof[name] = evidence
    write_json(args.output / "equivalence.json", proof)
    host_usage = resource.getrusage(resource.RUSAGE_SELF)
    write_json(args.output / "capture_resources.json", {
        "source_process_wall_s": time.perf_counter() - total_started,
        "process_cpu_s": host_usage.ru_utime + host_usage.ru_stime, "process_peak_rss_kib": host_usage.ru_maxrss,
        "torch_max_memory_allocated_bytes": torch.cuda.max_memory_allocated(),
        "torch_max_memory_reserved_bytes": torch.cuda.max_memory_reserved(),
        "device_global_vram_peak_bytes": None,
        "passes_started": len(results),
    })
    for name, result in proof.items():
        print(name, json.dumps({k: v for k, v in result.items() if k != "reference_fallback_calls"}, sort_keys=True))
    return 0 if all(result["pass"] for result in proof.values()) else 5


if __name__ == "__main__":
    sys.exit(main())
