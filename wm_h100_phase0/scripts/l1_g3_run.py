#!/usr/bin/env python3
"""Freeze, calibrate, and run the bounded CPU intervention for Walker."""

import argparse
import json
import os
import random
import subprocess
from datetime import datetime, timezone

from fetch_tdmpc2 import sha256
from l1_analyze import ROOT, RUNS, read_json


TASK = "walker-walk"
FORMAL = ROOT / "analysis/bmk-l1-tdmpc2-adarep/formal"
FROZEN = ROOT / "protocol_frozen.json"
DESIGN = FORMAL / "g3_design.json"


def freeze(protocol, cpus):
    cpu_set = sorted({int(core) for core in cpus.split(",")})
    if not set(cpu_set) <= os.sched_getaffinity(0) or len(cpu_set) != 4:
        raise ValueError("Select four available same-node CPU cores")
    if read_json(FORMAL / "counter_summary.json")["walker_g2_status"] != "pass":
        raise ValueError("Walker needs scoped G2 evidence before scheduling resource tests")
    seeds = [int(seed) for seed, split in protocol["holdout_by_task_seed"][TASK].items() if split == "train"]
    random.Random(653).shuffle(seeds)
    calibration = [{"treatment": mode, "label": f"g3-calibration-{mode}-{index}"}
                   for index, mode in enumerate(("base", "limited", "limited", "base"))]
    batches = [{"treatment": mode, "label": f"g3-cpu-{group}-{mode}", "seeds": samples}
               for group, modes, samples in (("ab", ("base", "limited"), seeds[:3]),
                                             ("ba", ("limited", "base"), seeds[3:])) for mode in modes]
    design = {"frozen_at_utc": datetime.now(timezone.utc).isoformat(), "workload": TASK,
              "protocol_sha256": sha256(FROZEN), "g2_evidence_sha256": sha256(FORMAL / "counter_summary.json"),
              "fixed_affinity": cpu_set, "docker_cpu_period_us": 10000, "docker_limited_quota_us": 6000,
              "target_service_reduction_minimum": 0.20, "other_axis_change_maximum": 0.10,
              "minimum_absolute_sensitivity_delta": protocol["hardware"]["g3_absolute_delta_minimum"],
              "repetitions_per_seed_and_treatment": 3, "calibration_order": calibration, "batches": batches,
              "grouping": "Same natural controller branch, exact step, cursor, and initial seed. Within each matching 50-step/cursor window take the median latency, then give matching windows equal weight per episode and repetitions equal weight per seed.",
              "statistics": "Take per-seed limited/base - 1, then state-specific medians and replan-minus-reuse. Bootstrap paired seeds jointly using the main protocol's 10000 repetitions and seed."}
    with DESIGN.open("x") as stream:
        json.dump(design, stream, indent=2)
        stream.write("\n")


def execute(protocol, args):
    design = read_json(DESIGN)
    gpu = protocol["measurement"]["device"]
    cpus = ",".join(str(core) for core in design["fixed_affinity"])
    quota = str(design["docker_limited_quota_us"])
    if args.mode == "calibrate":
        for config in design["calibration_order"]:
            command = ["bash", "scripts/l1_g3_calibrate.sh", gpu, config["label"], cpus]
            if config["treatment"] == "limited":
                command.append(quota)
            subprocess.run(command, cwd=ROOT, check=True)
        return
    if not read_json(FORMAL / "g3_calibration_summary.json")["target_axis_verified"]:
        raise ValueError("Calibrate and confirm the isolated CPU resource intervention first")
    batches = [config for config in design["batches"] if not args.batch or config["label"] in args.batch]
    run_workload(protocol, design, batches)


def run_workload(protocol, design, batches):
    gpu = protocol["measurement"]["device"]
    cpus = ",".join(str(core) for core in design["fixed_affinity"])
    quota = str(design["docker_limited_quota_us"])
    for config in batches:
        env = {**os.environ, "PHASE0_L1_CPUSET": cpus}
        env.pop("PHASE0_L1_CPU_QUOTA_US", None)
        if config["treatment"] == "limited":
            env["PHASE0_L1_CPU_QUOTA_US"] = quota
        command = ["bash", "scripts/l1_run.sh", gpu, config["label"], "--task", TASK, "--phase", "counter",
                   "--capture", "light", "--compile", "--prewarm-variants", "--methods", "adarep",
                   "--protocol", "/work/protocol_frozen.json", "--threads", str(protocol["measurement"]["threads"]),
                   "--warmups", str(protocol["measurement"]["complete_episode_warmups_per_method"]),
                   "--repeats", str(design["repetitions_per_seed_and_treatment"]), "--seeds", *map(str, config["seeds"])]
        for name, value in protocol["controller"].items():
            if name != "horizon":
                command.extend((f"--{name.replace('_', '-')}", str(value)))
        if (RUNS / config["label"]).exists():
            raise FileExistsError(f"The evidence path for {config['label']} already exists")
        subprocess.run(command, cwd=ROOT, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "calibrate", "run"))
    parser.add_argument("--cpus", default="8,9,10,11")
    parser.add_argument("--batch", nargs="+")
    args = parser.parse_args()
    protocol = read_json(FROZEN)["BMK-L1"]
    if args.mode == "freeze":
        freeze(protocol, args.cpus)
    else:
        execute(protocol, args)


if __name__ == "__main__":
    main()
