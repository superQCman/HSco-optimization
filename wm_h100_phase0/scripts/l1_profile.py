#!/usr/bin/env python3
"""Profile the preregistered matched Walker steps on an idle H100."""

import argparse
import json
import os
import subprocess
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASK = "walker-walk"
RUNS = ROOT / "runs/bmk-l1-tdmpc2-adarep"


def first_matched_pair(path):
    groups = defaultdict(dict)
    with path.open() as stream:
        for row in map(json.loads, stream):
            if row["trigger"] not in ("deviation_exceeded", "reuse_suffix"):
                continue
            step = int(row["decision_id"].rsplit(":", 1)[-1])
            groups[(step // 50, row["cursor_before"])].setdefault(row["selected_path"], step)
    for (window, cursor), paths in sorted(groups.items()):
        if len(paths) == 2:
            return {"window": window, "cursor": cursor, **paths}
    raise ValueError(f"No preregistered matched pair in {path}")


def run(profile, tag, seed, policy, measurements, protocol, steps=None):
    label = f"{tag}-{seed}"
    args = ["bash", str(ROOT / "scripts/l1_run.sh"), measurements["device"], label,
            "--task", TASK, "--phase", "counter", "--capture", "timeline",
            "--protocol", "/work/protocol_frozen.json", "--compile", "--prewarm-variants",
            "--warmups", str(measurements["complete_episode_warmups_per_method"]),
            "--threads", str(measurements["threads"]), "--seeds", str(seed), "--methods"]
    args += ["baseline", "adarep"] if profile == "nsys" else ["adarep"]
    args += ["--repeats", str(protocol["deep_profile"]["counter_repetitions"] if profile == "ncu" else 1)]
    for name in ("interval", "epsilon0", "alpha_delta", "alpha_l", "gamma", "window"):
        args.extend((f"--{name.replace('_', '-')}", str(policy[name])))
    env = {**os.environ, "PHASE0_L1_PROFILER": profile}
    if steps:
        env["PHASE0_L1_NVTX"] = " ".join(f"phase0_act_{step}/" for step in sorted(steps))
    return subprocess.run(args, env=env, check=False).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("nsys", "ncu"), required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--seeds", type=int, nargs="+")
    args = parser.parse_args()
    protocol = json.loads((ROOT / "protocol_frozen.json").read_text())["BMK-L1"]
    declared = protocol["deep_profile"]["seed_candidates_by_task"][TASK]
    seeds = args.seeds or declared
    if not set(seeds) <= set(declared):
        parser.error("Use preregistered Walker profile seeds")
    observations = {}
    for seed in seeds:
        trace = RUNS / f"formal-light-{TASK}" / "episodes" / f"{TASK}-{seed}-adarep-0" / "logical_ir"
        pair = first_matched_pair(trace / "decisions.jsonl")
        observations[seed] = {"source": str(trace.relative_to(ROOT)), "selected": pair,
                              "run": f"{args.label}-{seed}", "subprocess_exit": None}
    analysis = ROOT / "analysis/bmk-l1-tdmpc2-adarep" / f"{args.label}.json"
    with analysis.open("x") as stream:
        json.dump(observations, stream, indent=2)
    for seed, record in observations.items():
        chosen = record["selected"]
        steps = (chosen["replan"], chosen["reuse"]) if args.mode == "ncu" else None
        record["subprocess_exit"] = run(args.mode, args.label, seed, protocol["controller"],
                                        protocol["measurement"], protocol, steps)
        analysis.write_text(json.dumps(observations, indent=2) + "\n")
    if any(record["subprocess_exit"] for record in observations.values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
