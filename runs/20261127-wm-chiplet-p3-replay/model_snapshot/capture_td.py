"""Reference controller capture and tiled functional replay for the frozen Walker prefix."""
import argparse
import base64
from collections import Counter
from contextlib import contextmanager, nullcontext
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys
import time

import numpy as np
import torch
from torch.multiprocessing.reductions import StorageWeakRef
from torch.utils._python_dispatch import TorchDispatchMode

from mapping import blocks, gemm

sys.path.insert(0, "/work/scripts")
from l1_episode import ROOT, Replanner, TDMPC2, episode_config, load_cfg, make_env, set_seed

RUN = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, allow_nan=False, indent=2)
        stream.write("\n")


def write_rows(path, rows):
    with path.open("x") as stream:
        for row in rows:
            stream.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")


def tensors(tree):
    if isinstance(tree, torch.Tensor):
        yield tree
    elif isinstance(tree, (tuple, list)):
        for child in tree:
            yield from tensors(child)
    elif isinstance(tree, dict):
        for child in tree.values():
            yield from tensors(child)


def scalar(value):
    if value is None or type(value) in (bool, str, int):
        return value
    if type(value) is float:
        return value if np.isfinite(value) else str(value)
    if isinstance(value, (tuple, list)):
        return [scalar(child) for child in value]
    return str(value) if not isinstance(value, torch.Tensor) else None


def dtype(tensor):
    return str(tensor.dtype).replace("torch.", "")


class OperatorCapture(TorchDispatchMode):
    def __init__(self, agent):
        self.step = 0
        self.stage = "setup"
        self.rows = []
        self.objects = []
        self.storage_ids = {}
        self.versions = {}
        self.calls = []
        for name, tensor in list(agent.model.named_parameters()) + list(agent.model.named_buffers()):
            self.register(tensor, "checkpoint", name)
        self.register(agent._prev_mean, "controller_init", "planner_warm_mean")

    def register(self, tensor, origin, label=None):
        key = StorageWeakRef(tensor.untyped_storage())
        if key not in self.storage_ids:
            obj = len(self.objects)
            self.storage_ids[key] = obj
            self.versions[obj] = 0
            self.objects.append({"object_id": obj, "storage_bytes": tensor.untyped_storage().nbytes(),
                                 "origin": origin, "label": label, "first_event": len(self.rows)})
        return self.storage_ids[key]

    def describe(self, tensor, origin="implicit_input"):
        obj = self.register(tensor, origin)
        return {"object": obj, "version": self.versions[obj], "shape": list(tensor.shape),
                "stride": list(tensor.stride()), "storage_offset_elements": tensor.storage_offset(),
                "item_bytes": tensor.element_size(), "dtype": dtype(tensor)}

    def marker(self, name, **metadata):
        event_id = len(self.rows)
        self.rows.append({"event_id": event_id, "logical_step": self.step, "stage": self.stage,
                          "name": name, **metadata})
        return event_id

    def expired(self):
        released = [key for key in self.storage_ids if key.expired()]
        if released:
            self.marker("retire_storage", free=[self.storage_ids.pop(key) for key in released])

    @contextmanager
    def scope(self, name):
        old = self.stage
        self.stage = name.replace("phase0_", "")
        self.marker("begin_task")
        yield
        self.expired()
        self.marker("branch_visible" if self.stage == "monitor" else "end_task")
        self.stage = old

    def execute(self, func, args, kwargs):
        return func(*args, **kwargs)

    def __torch_dispatch__(self, func, types, args=(), kwargs=None):
        kwargs = kwargs or {}
        before = [self.describe(t) for t in tensors((args, kwargs))]
        values = {field.name: args[i] if i < len(args) else kwargs[field.name]
                  for i, field in enumerate(func._schema.arguments)
                  if i < len(args) or field.name in kwargs}
        written = {
            self.register(t, "implicit_input") for field in func._schema.arguments
            if field.name in values and field.alias_info and field.alias_info.is_write
            for t in tensors(values[field.name])
        }
        scalars = {key: scalar(value) for key, value in values.items() if not list(tensors(value))}
        name = str(func)
        # Preserve exact small index lists; larger lists keep view metadata and an explicit omission.
        indexes = []
        if name in {"aten.index.Tensor", "aten.index_select.default", "aten.gather.default"}:
            for t in list(tensors(args))[1:]:
                if dtype(t) in {"int64", "int32", "bool"}:
                    indexes.append({"shape": list(t.shape), "values": t.detach().cpu().tolist()
                                    if t.numel() <= 1024 else None})
        result = self.execute(func, args, kwargs)
        first_object = len(self.objects)
        for obj in written:
            self.versions[obj] += 1
        after = [self.describe(t, "operator") for t in tensors(result)]
        produced = sorted(written | {v["object"] for v in after if v["object"] >= first_object})
        self.marker(name, inputs=before, outputs=after, produced=produced,
                    inplace_mutations=sorted(written), scalars=scalars, index_lists=indexes)
        return result

    @contextmanager
    def model_calls(self, model):
        originals = {}
        for name in ("encode", "next", "reward", "pi", "Q"):
            original = getattr(model, name)
            originals[name] = original

            def observed(*args, _name=name, _original=original, **kwargs):
                begin = len(self.rows)
                value = _original(*args, **kwargs)
                self.calls.append({"logical_step": self.step, "stage": self.stage, "method": _name,
                                   "first_event": begin, "past_last_event": len(self.rows),
                                   "input_shapes": [list(t.shape) for t in tensors((args, kwargs))],
                                   "output_shapes": [list(t.shape) for t in tensors(value)]})
                return value

            setattr(model, name, observed)
        try:
            yield
        finally:
            for name, original in originals.items():
                setattr(model, name, original)


class ScopedReplanner(Replanner):
    def __init__(self, agent, args, capture):
        super().__init__(agent, "adarep", args)
        self.capture = capture

    def region(self, name):
        return self.capture.scope(name) if self.capture is not None else super().region(name)


class TiledReference(TorchDispatchMode):
    def __init__(self, effective, quality):
        self.config = effective
        self.quality = quality
        self.count = 0
        self.block_count = 0
        self.failures = Counter()
        self.max_error = 0.
        self.fallback_ops = Counter()

    def reference_blocks(self, spec):
        return blocks(spec, self.config["hardware"], self.config["policy"])

    def __torch_dispatch__(self, func, types, args=(), kwargs=None):
        kwargs = kwargs or {}
        name = str(func)
        spec = gemm(name, [(list(t.shape), dtype(t)) for t in tensors((args, kwargs))], kwargs)
        expected = func(*args, **kwargs)
        if spec is None:
            self.fallback_ops[name] += 1
            return expected
        output = torch.empty_like(expected)
        left, right = args[-2:]
        for b, m0, m1, n0, n1 in self.reference_blocks(spec):
            if name == "aten.bmm.default":
                output[b, m0:m1, n0:n1] = torch.mm(left[b, m0:m1, :], right[b, :, n0:n1])
            elif spec.bias:
                output[m0:m1, n0:n1] = torch.addmm(args[0][n0:n1], left[m0:m1, :], right[:, n0:n1])
            else:
                output[m0:m1, n0:n1] = torch.mm(left[m0:m1, :], right[:, n0:n1])
            self.block_count += 1
        self.count += 1
        error = float((expected - output).abs().max())
        self.max_error = max(self.max_error, error)
        if not torch.allclose(expected, output, rtol=self.quality["gemm_rtol"],
                              atol=self.quality["gemm_atol"]):
            self.failures[name] += 1
        return output


def physics_state(env):
    layer = env
    for _ in range(8):
        if hasattr(layer, "physics"):
            return layer.physics.get_state().tolist()
        layer = getattr(layer, "env", None)
        if layer is None:
            break
    raise RuntimeError("Could not locate the wrapped MuJoCo state")


def encoded_rng(state):
    return base64.b64encode(bytes(state.tolist())).decode()


def run_prefix(agent, cfg, settings, *, capture=None, tiled=None, step_observer=None):
    set_seed(settings["seed"])
    cfg.seed = settings["seed"]
    env = make_env(cfg)
    agent._prev_mean.zero_()
    controller = ScopedReplanner(agent, argparse.Namespace(**settings["controller"]), capture)
    obs = env.reset()
    initial = {
        "physics_state": physics_state(env), "observation": obs.tolist(),
        "torch_cpu_rng": encoded_rng(torch.get_rng_state()),
        "torch_cuda_rng": encoded_rng(torch.cuda.get_rng_state()),
        "plan": None, "forecast": None, "monitor_history": [], "cursor": 0,
        "planner_warm_mean": agent._prev_mean.cpu().tolist(),
    }
    torch.cuda.synchronize()
    started = time.perf_counter()
    steps = []
    with capture.model_calls(agent.model) if capture is not None else nullcontext():
        for step in range(settings["steps"]):
            if capture is not None:
                capture.step = step
                capture.stage = "controller"
                capture.expired()
                observation = capture.describe(obs, "observation")
                capture.marker("observation_ready", output=observation)
            with capture if capture is not None else tiled if tiled is not None else nullcontext():
                action, decision = controller.act(obs, step)
            if capture is not None:
                capture.marker("action_ready", input=capture.describe(action))
                state = {
                    "plan": capture.describe(controller.action_plan),
                    "nominal": [capture.describe(t) for t in controller.nominal],
                    "latent": capture.describe(controller.last_z),
                    "previous_action": capture.describe(controller.last_action),
                    "warm_mean": capture.describe(agent._prev_mean),
                }
                visibility = next(row["event_id"] for row in reversed(capture.rows)
                                  if row["name"] == "branch_visible")
                decision["visibility_event"] = visibility
                decision["controller_objects"] = state
            if not torch.isfinite(action).all() or not (action.abs() <= 1).all():
                raise RuntimeError(f"invalid action at step {step}")
            next_obs, reward, done, _ = env.step(action)
            if done or not np.isfinite(reward) or not torch.isfinite(next_obs).all():
                raise RuntimeError(f"invalid environment transition at step {step}")
            if step_observer is not None:
                decision["reference_checks"] = step_observer(controller, env)
            steps.append({**decision, "observation": obs.tolist(), "action": action.tolist(),
                          "reward": float(reward), "next_observation": next_obs.tolist()})
            obs = next_obs
    torch.cuda.synchronize()
    seconds = time.perf_counter() - started
    return {
        "steps": steps, "closed_loop_source_wall_s": seconds, "initial_state": initial,
        "reason_counts": Counter(step["reason"] for step in steps),
        "partial_return": sum(step["reward"] for step in steps), "official_normalized_return": None,
    }


BRANCH_FIELDS = ("step", "path", "reason", "cursor_before", "plan_before", "plan_step", "cursor_after")
VALUE_FIELDS = ("observation", "action", "reward", "next_observation")


def compare(base, other, rtol, atol):
    differing_branch_steps = []
    differing_value_steps = []
    worst = {key: 0. for key in VALUE_FIELDS}
    if len(base["steps"]) != len(other["steps"]):
        raise ValueError("mismatched window length")
    for a, b in zip(base["steps"], other["steps"]):
        if any(a[key] != b[key] for key in BRANCH_FIELDS):
            differing_branch_steps.append(a["step"])
        for key in VALUE_FIELDS:
            x, y = np.asarray(a[key]), np.asarray(b[key])
            worst[key] = max(worst[key], float(np.max(np.abs(x - y))))
            if not np.allclose(x, y, atol=atol, rtol=rtol):
                differing_value_steps.append({"step": a["step"], "key": key})
    same_initial = base["initial_state"] == other["initial_state"]
    return {"pass": same_initial and not differing_branch_steps and not differing_value_steps,
            "same_initial_state": same_initial, "branch_differences": differing_branch_steps,
            "out_of_tolerance": differing_value_steps, "max_abs_diff": worst, "rtol": rtol, "atol": atol}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("capture", "tiled-reference"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    case = json.loads((RUN / "configs/TD_SCENARIO.json").read_text())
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
    effective = episode_config(agent, argparse.Namespace(task=case["task"], **case["controller"]), case["seed"], "adarep")
    for key, value in case["planner"].items():
        reported = effective["planner_eval_mode" if key == "eval_mode" else key]
        assert reported == value, (key, reported, value)
    effective["source_runtime"] = {
        "device": torch.cuda.get_device_name(0), "torch": torch.__version__, "cuda": torch.version.cuda,
        "tf32_matmul": torch.backends.cuda.matmul.allow_tf32, "deterministic": True,
        "dm_control": importlib.metadata.version("dm-control"), "mujoco": importlib.metadata.version("mujoco"),
    }
    write_json(args.output / "reference_config.json", effective)
    if args.mode == "capture":
        baseline = run_prefix(agent, cfg, case)
        write_json(args.output / "t0.json", baseline)
        collector = OperatorCapture(agent)
        captured = run_prefix(agent, cfg, case, capture=collector)
        write_json(args.output / "trace.json", captured)
        write_json(args.output / "objects.json", collector.objects)
        write_rows(args.output / "aten_calls.jsonl", collector.rows)
        write_rows(args.output / "model_calls.jsonl", collector.calls)
        report = compare(baseline, captured, 0., 0.)
        report["monitor_fields_exact"] = all(
            all(a[k] == b[k] for k in ("deviation", "sensitivity", "threshold"))
            for a, b in zip(baseline["steps"], captured["steps"]))
        report["pass"] &= report["monitor_fields_exact"]
        report["source_only_wall_s"] = {mode: out["closed_loop_source_wall_s"]
                                        for mode, out in (("t0", baseline), ("capture", captured))}
        report["reason_counts"] = captured["reason_counts"]
        report["operator_events"] = len(collector.rows)
        report["model_calls"] = dict(Counter(row["method"] for row in collector.calls))
        write_json(args.output / "paired.json", report)
        print(json.dumps(report))
        return 0 if report["pass"] else 4

    baseline = json.loads((RUN / "raw/P2/td_capture/t0.json").read_text())
    results = {}
    for name in ("A", "B"):
        cfg_path = RUN / f"configs/effective_{name}.json"
        candidate = json.loads(cfg_path.read_text())
        mode = TiledReference(candidate["effective"], case["quality"])
        outcome = run_prefix(agent, cfg, case, tiled=mode)
        write_json(args.output / f"{name}_rollout.json", outcome)
        results[name] = compare(baseline, outcome, case["quality"]["rollout_rtol"],
                                case["quality"]["rollout_atol"])
        results[name].update({
            "effective_config_hash": candidate["effective_config_hash"],
            "gemm_comparisons": mode.count, "block_count": mode.block_count,
            "gemms_out_of_tolerance": mode.failures, "max_gemm_abs_diff": mode.max_error,
            "source_gpu_fallback_ops": mode.fallback_ops,
        })
        results[name]["pass"] &= (mode.count > 0 and not mode.failures)
        print(name, json.dumps({k: v for k, v in results[name].items() if k != "source_gpu_fallback_ops"}))
    write_json(args.output / "equivalence.json", results)
    return 0 if all(result["pass"] for result in results.values()) else 5


if __name__ == "__main__":
    sys.exit(main())
