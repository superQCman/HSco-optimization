#!/usr/bin/env python3
"""Run official TD-MPC2 episodes and the two replanning wrappers on a single GPU."""

import argparse
import hashlib
import json
import math
import random
import sys
import time
from collections import Counter, deque
from contextlib import nullcontext
from pathlib import Path

import hydra
import numpy as np
import torch
from hydra.core.hydra_config import HydraConfig
from omegaconf import OmegaConf


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "sources/tdmpc2/tdmpc2"
sys.path.insert(0, str(SOURCE))

from common.parser import parse_cfg
from common.seed import set_seed
from envs import make_env
from tdmpc2 import TDMPC2


class Replanner:
    """Execute one controller's action policy. Each instance belongs to one episode."""

    def __init__(self, agent, method, args, timeline=False):
        self.agent = agent
        self.method = method
        self.args = args
        self.timeline = timeline
        self.action_plan = None
        self.nominal = None
        self.last_z = None
        self.last_action = None
        self.last_plan_step = None
        self.cursor = 0
        self.deviations = deque(maxlen=args.window)
        self.sensitivities = deque(maxlen=args.window)

    def region(self, name):
        if self.timeline:
            return torch.cuda.nvtx.range(name)
        return nullcontext()

    def monitor(self, obs):
        z = self.agent.model.encode(obs, None)
        if self.last_z is None:
            return z, None, None, None

        deviation = torch.linalg.vector_norm(z - self.nominal[self.cursor])
        sensitivity = torch.linalg.vector_norm(z - self.last_z) / (
            torch.linalg.vector_norm(self.last_action) + self.args.gamma
        )
        d, sensitivity = torch.stack((deviation, sensitivity)).tolist()
        if not (math.isfinite(d) and math.isfinite(sensitivity)):
            self.deviations.clear()
            self.sensitivities.clear()
            return z, None, None, None

        self.deviations.append(d)
        self.sensitivities.append(sensitivity)
        d_mean = sum(self.deviations) / len(self.deviations)
        l_mean = sum(self.sensitivities) / len(self.sensitivities)
        threshold = self.args.epsilon0 * math.exp(-self.args.alpha_delta * d_mean - self.args.alpha_l * l_mean)
        return z, d, sensitivity, threshold

    @torch.no_grad()
    def act(self, obs, step):
        cursor_before = self.cursor
        plan_before = self.last_plan_step
        z = d = sensitivity = threshold = None
        if self.method == "adarep":
            obs = obs.to(self.agent.device, non_blocking=True).unsqueeze(0)
            with self.region("phase0_monitor"):
                z, d, sensitivity, threshold = self.monitor(obs)

        if step == 0:
            reason = "episode_reset"
        elif self.method == "baseline":
            reason = "stepwise"
        elif cursor_before == self.agent.cfg.horizon:
            reason = "plan_exhausted"
        elif self.method == "fixed" and cursor_before == self.args.interval:
            reason = "fixed_interval"
        elif self.method == "adarep" and threshold is None:
            reason = "nonfinite_monitor"
        elif self.method == "adarep" and d > threshold:
            reason = "deviation_exceeded"
        else:
            reason = "reuse_suffix"

        called_planner = reason != "reuse_suffix"
        if called_planner:
            with self.region("phase0_plan"):
                if self.method == "baseline":
                    action = self.agent.act(obs, t0=step == 0, eval_mode=False)
                else:
                    if self.method == "fixed":
                        obs = obs.to(self.agent.device, non_blocking=True).unsqueeze(0)
                    self.action_plan = self.agent.plan(
                        obs, t0=step == 0, eval_mode=False, return_plan=True,
                        encoded_obs=z, warm_start_age=max(1, cursor_before),
                    )
            self.last_plan_step = step
            self.cursor = 0

            if self.method == "adarep":
                with self.region("phase0_predict_plan"):
                    self.nominal = [z]
                    for planned_action in self.action_plan:
                        self.nominal.append(self.agent.model.next(
                            self.nominal[-1], planned_action.unsqueeze(0), None,
                        ))

        if self.method != "baseline":
            planned_action = self.action_plan[self.cursor]
            if self.method == "adarep":
                self.last_z = z
                self.last_action = planned_action
            with self.region("phase0_action"):
                action = planned_action.cpu()

        self.cursor += 1
        record = {
            "step": step, "path": "replan" if called_planner else "reuse",
            "reason": reason, "cursor_before": cursor_before, "plan_before": plan_before,
            "plan_step": self.last_plan_step, "cursor_after": self.cursor,
            "deviation": d, "sensitivity": sensitivity, "threshold": threshold,
        }
        return action, record


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, allow_nan=False, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def load_cfg(task, checkpoint, compile_planner):
    with hydra.initialize_config_dir(config_dir=str(SOURCE), version_base="1.3"):
        cfg = hydra.compose(config_name="config", return_hydra_config=True, overrides=[
            f"task={task}", "model_size=5", f"checkpoint={checkpoint}",
            f"compile={str(compile_planner).lower()}", "enable_wandb=false", "save_video=false",
        ])
        cfg.hydra.runtime.cwd = str(ROOT)
        HydraConfig.instance().set_config(cfg)
        return parse_cfg(OmegaConf.masked_copy(cfg, [key for key in cfg if key != "hydra"]))


def episode_config(agent, args, seed, method):
    cfg = agent.cfg
    return {
        "task": args.task, "seed": seed, "method": method, "model_size": cfg.model_size,
        "mpc": cfg.mpc, "horizon": cfg.horizon, "iterations": cfg.iterations,
        "num_samples": cfg.num_samples, "num_pi_trajs": cfg.num_pi_trajs,
        "num_elites": cfg.num_elites, "action_dim": cfg.action_dim, "latent_dim": cfg.latent_dim,
        "mlp_dim": cfg.mlp_dim, "enc_dim": cfg.enc_dim, "num_enc_layers": cfg.num_enc_layers,
        "num_q": cfg.num_q, "num_bins": cfg.num_bins, "obs_shape": cfg.obs_shape["state"],
        "compile": cfg.compile, "planner_eval_mode": False, "dtype": str(next(agent.model.parameters()).dtype),
        "controller": {key: getattr(args, key) for key in (
            "interval", "epsilon0", "alpha_delta", "alpha_l", "gamma", "window",
        )},
    }


def compile_counts():
    from torch._dynamo.utils import counters

    return {"unique_graphs": int(counters["stats"]["unique_graphs"]),
            "dynamo_frames": int(counters["frames"]["total"])}


@torch.no_grad()
def warm_planner_variants(agent, args):
    """Materialize steady-state graph variants outside timed closed-loop runs."""
    start = time.perf_counter_ns()
    set_seed(900000)
    agent.cfg.seed = 900000
    env = make_env(agent.cfg)
    obs = env.reset().to(agent.device).unsqueeze(0)
    latent = agent.model.encode(obs, None)
    variants = []
    for method in args.methods:
        ages = [1]
        if method == "fixed":
            ages = [args.interval]
        elif method == "adarep":
            ages = list(range(1, agent.cfg.horizon + 1))
        for t0, age in [(True, 1)] + [(False, age) for age in ages]:
            before = compile_counts()
            for _ in range(2):
                if method == "baseline":
                    agent.plan(obs, t0=t0, eval_mode=False, task=None).cpu()
                else:
                    agent.plan(obs, t0=t0, eval_mode=False, return_plan=True,
                               encoded_obs=latent if method == "adarep" else None, warm_start_age=age)
            torch.cuda.synchronize()
            variants.append({"method": method, "episode_start": t0, "plan_age": age,
                             "compile_counters_before": before, "compile_counters_after": compile_counts()})
    return {"seed": 900000, "warmup_ns": time.perf_counter_ns() - start, "variants": variants,
            "scope": "Planner invocation only. Excluded from all natural samples and formal timings."}


def run_episode(agent, args, seed, method, output=None):
    from l1_ir import write_logical_ir

    started = time.perf_counter_ns()
    set_seed(seed)
    agent.cfg.seed = seed
    env = make_env(agent.cfg)
    controller = Replanner(agent, method, args, timeline=output is not None and args.capture == "timeline")
    action_hash = hashlib.sha256()
    reward_hash = hashlib.sha256()
    counts = Counter()
    decisions = []
    timings = []
    reward_sum = 0.0
    trace = output is not None and args.capture != "t0"
    compile_before = compile_counts() if agent.cfg.compile else None
    torch.cuda.synchronize()
    service_start = time.perf_counter_ns()
    obs = env.reset()
    done = False
    step = 0
    while not done:
        if trace:
            step_start = time.perf_counter_ns()
        if controller.timeline:
            with controller.region(f"phase0_act_{step}"):
                action, decision = controller.act(obs, step)
        else:
            action, decision = controller.act(obs, step)
        if trace:
            action_end = time.perf_counter_ns()
        array = action.numpy()
        if not np.isfinite(array).all() or (np.abs(array) > 1.000001).any():
            raise ValueError(f"Invalid action at env step {step}")
        with controller.region("phase0_env_step"):
            obs, reward, done, info = env.step(action)
        if trace:
            timings.append({"step": step, "start_ns": step_start - service_start,
                            "action_ns": action_end - step_start,
                            "env_and_validation_ns": time.perf_counter_ns() - action_end})
            decisions.append(decision)
        reward_sum += float(reward)
        if not math.isfinite(reward_sum):
            raise ValueError(f"Nonfinite return at env step {step}")
        action_hash.update(array.tobytes())
        reward_hash.update(float(reward).hex().encode() + b"\n")
        counts[decision["reason"]] += 1
        step += 1
    torch.cuda.synchronize()
    elapsed_ns = time.perf_counter_ns() - service_start
    compile_after = compile_counts() if compile_before is not None else None
    if step != agent.cfg.episode_length:
        raise ValueError(f"Episode returned at step {step}, expected {agent.cfg.episode_length}")

    replans = step - counts["reuse_suffix"]
    cfg = agent.cfg
    dynamics_calls_per_plan = cfg.iterations * cfg.horizon + (cfg.horizon - 1 if cfg.num_pi_trajs else 0)
    dynamics_rows_per_plan = cfg.iterations * cfg.horizon * cfg.num_samples + (cfg.horizon - 1) * cfg.num_pi_trajs
    forecast_calls = replans * cfg.horizon if method == "adarep" else 0
    summary = {
        "task": args.task, "seed": seed, "method": method, "phase": args.phase,
        "capture": args.capture, "steps": step, "episode_return": reward_sum,
        "normalized_return": reward_sum / (2 * cfg.episode_length),
        "success": None, "success_missing_reason": "DMControl locomotion uses continuous rewards, no task success flag",
        "valid_action_and_horizon": True, "replans": replans, "reuses": counts["reuse_suffix"],
        "reason_counts": dict(counts), "dynamics_model_calls": replans * dynamics_calls_per_plan + forecast_calls,
        "dynamics_state_rows": replans * dynamics_rows_per_plan + forecast_calls,
        "cached_rollout_dynamics_calls": forecast_calls,
        "encode_calls": step if method == "adarep" else replans,
        "action_sha256": action_hash.hexdigest(), "reward_sha256": reward_hash.hexdigest(),
        "new_compile_graphs": compile_after["unique_graphs"] - compile_before["unique_graphs"]
        if compile_before is not None else 0,
    }
    if output is not None:
        config = episode_config(agent, args, seed, method)
        write_json(output / "result.json", summary)
        write_json(output / "config.json", config)
        write_json(output / "h100_observations/episode.json", {
            "source_kind": "measured_h100", "time_unit": "ns", "service_e2e": elapsed_ns,
            "create_environment_before_timing": service_start - started,
            "reset_in_service_scope": True, "steps": timings,
            "compile_counts_before": compile_before, "compile_counts_after": compile_after,
        })
        if trace:
            write_logical_ir(output, summary, config, decisions, args)
    print(json.dumps({**summary, "service_seconds": elapsed_ns / 1e9}), flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, choices=("walker-walk", "cheetah-run", "finger-spin"))
    parser.add_argument("--phase", required=True, choices=("smoke", "pilot", "formal", "counter"))
    parser.add_argument("--protocol", type=Path)
    parser.add_argument("--capture", choices=("t0", "light", "timeline"), default="light")
    parser.add_argument("--nsys-capture-api", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seeds", nargs="+", type=int, required=True)
    parser.add_argument("--methods", nargs="+", choices=("baseline", "fixed", "adarep"),
                        default=("baseline", "fixed", "adarep"))
    parser.add_argument("--warmups", type=int, default=0)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--compile", action="store_true")
    parser.add_argument("--prewarm-variants", action="store_true")
    parser.add_argument("--interval", type=int, default=2)
    parser.add_argument("--epsilon0", type=float, default=1.0)
    parser.add_argument("--alpha-delta", type=float, default=0.2)
    parser.add_argument("--alpha-l", type=float, default=0.2)
    parser.add_argument("--gamma", type=float, default=0.1)
    parser.add_argument("--window", type=int, default=10)
    args = parser.parse_args()
    if args.nsys_capture_api and args.capture != "timeline":
        parser.error("The Nsight Systems API range requires timeline capture")
    if not (args.repeats >= 1 and args.warmups >= 0 and args.threads >= 1 and args.window >= 1):
        parser.error("Invalid run, threading, or smoothing count")
    values = (args.epsilon0, args.gamma, args.alpha_delta, args.alpha_l)
    if not all(math.isfinite(value) for value in values) or min(values) < 0 or min(values[:2]) <= 0:
        parser.error("Invalid adaptive replanning coefficients")
    if len(args.seeds) != len(set(args.seeds)) or min(args.seeds) < 0 or max(args.seeds) >= 900000:
        parser.error("Seeds must be distinct and in [0,900000)")
    if len(args.methods) != len(set(args.methods)):
        parser.error("Choose distinct methods")
    if args.prewarm_variants and not args.compile:
        parser.error("Planner variant prewarming requires compiled planning")
    args.protocol_sha256 = None
    args.dataset_splits = {}
    if args.protocol is not None:
        frozen_bytes = args.protocol.read_bytes()
        frozen = json.loads(frozen_bytes)["BMK-L1"]
        args.protocol_sha256 = hashlib.sha256(frozen_bytes).hexdigest()
        args.dataset_splits = frozen["holdout_by_task_seed"][args.task]
        if any(str(seed) not in args.dataset_splits for seed in args.seeds):
            parser.error("Requested sample was absent from the frozen split")
        if any(getattr(args, field) != frozen["controller"][field] for field in (
            "interval", "epsilon0", "alpha_delta", "alpha_l", "gamma", "window",
        )):
            parser.error("Requested controller differs from the frozen protocol")
    elif args.phase == "formal":
        parser.error("Formal data require a frozen sample manifest")
    args.output.mkdir(parents=True, exist_ok=False)
    checkpoint = ROOT / "checkpoints/tdmpc2" / f"{args.task}-1.pt"
    args.checkpoint_sha256 = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    args.patch_sha256 = hashlib.sha256((ROOT / "deployment/bmk-l1-tdmpc2-adarep/return_plan.patch").read_bytes()).hexdigest()
    set_seed(args.seeds[0])
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    torch.backends.cudnn.benchmark = True
    if torch.cuda.device_count() != 1:
        raise RuntimeError("Expected one complete CUDA device")

    cfg = load_cfg(args.task, checkpoint, args.compile)
    if not 1 <= args.interval <= cfg.horizon:
        parser.error("Fixed interval must be within the planner horizon")
    initial_env = make_env(cfg)
    start = time.perf_counter_ns()
    agent = TDMPC2(cfg)
    state = torch.load(checkpoint, map_location="cpu", weights_only=True)
    agent.load(state)
    torch.cuda.synchronize()
    model_load_ns = time.perf_counter_ns() - start
    del initial_env, state
    write_json(args.output / "runtime.json", {
        "device": torch.cuda.get_device_name(0), "torch": torch.__version__,
        "cuda": torch.version.cuda, "cudnn": torch.backends.cudnn.version(),
        "allow_tf32_matmul": torch.backends.cuda.matmul.allow_tf32,
        "allow_tf32_cudnn": torch.backends.cudnn.allow_tf32,
        "cudnn_benchmark": torch.backends.cudnn.benchmark, "compile": args.compile,
        "checkpoint_sha256": args.checkpoint_sha256, "patch_sha256": args.patch_sha256,
        "protocol_sha256": args.protocol_sha256, "dataset_splits": args.dataset_splits,
        "num_threads": torch.get_num_threads(), "num_interop_threads": torch.get_num_interop_threads(),
        "model_load_ns": model_load_ns, "argv": sys.argv,
    })

    if args.prewarm_variants:
        warming = warm_planner_variants(agent, args)
        write_json(args.output / "planner_prewarm.json", warming)
        print(f"Prewarmed {len(warming['variants'])} planner variants in {warming['warmup_ns'] / 1e9:.3f}s", flush=True)
    for method in args.methods:
        for warmup in range(args.warmups):
            run_episode(agent, args, 900000 + warmup, method)

    order = random.Random(3841)
    attempts = []
    for seed in args.seeds:
        for repeat in range(args.repeats):
            methods = list(args.methods)
            order.shuffle(methods)
            for method in methods:
                attempts.append((seed, repeat, method))
    write_json(args.output / "attempts.json", attempts)

    any_failure = False
    if args.nsys_capture_api:
        torch.cuda.cudart().cudaProfilerStart()
    try:
        for seed, repeat, method in attempts:
            output = args.output / f"{args.task}-{seed}-{method}-{repeat}"
            try:
                run_episode(agent, args, seed, method, output)
            except Exception as exc:
                any_failure = True
                write_json(output / "failure.json", {"task": args.task, "method": method,
                                                     "seed": seed, "repeat": repeat, "detail": repr(exc)})
                print(f"Episode failed: {output.name}: {exc}", file=sys.stderr, flush=True)
    finally:
        if args.nsys_capture_api:
            torch.cuda.cudart().cudaProfilerStop()
    if any_failure:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
