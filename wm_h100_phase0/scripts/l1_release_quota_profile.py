#!/usr/bin/env python3
"""Collect a bounded AB/BA pair of Walker CPU-quota timelines."""

import argparse
import os
import re
import subprocess

from l1_release_supplement import FORMAL, OUT, ROOT, RUNS, TASK, dump, read_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--shared-gpu", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.tag):
        parser.error("Use a unique run tag")
    frozen = read_json(ROOT / "protocol_frozen.json")["BMK-L1"]
    quota = read_json(FORMAL / "g3_design.json")
    records = [{"seed": group["seeds"][0], "treatment": group["treatment"],
                "run": f"{args.tag}-{group['seeds'][0]}-{group['treatment']}"} for group in quota["batches"]]
    if any((RUNS / row["run"]).exists() for row in records):
        raise FileExistsError("A planned profiling run already exists")
    manifest = OUT / f"{args.tag}_design.json"
    design = {"runs": records, "scope": "Shared GPU exploratory timeline" if args.shared_gpu else "Idle H100 diagnostic",
              "reason_for_seed_choice": "First frozen G3 seed from each counterbalanced AB/BA group",
              "profile": "one full 500-step trajectory per seed and treatment with CUDA/NVTX and cgroup statistics"}
    dump(manifest, design)
    environment = {**os.environ, "PHASE0_L1_PROFILER": "nsys",
                   "PHASE0_L1_CPUSET": ",".join(map(str, quota["fixed_affinity"])),
                   "PHASE0_L1_ALLOW_SHARED_NSYS": "1" if args.shared_gpu else "0"}
    environment.pop("PHASE0_L1_CPU_QUOTA_US", None)
    for record in records:
        env = environment.copy()
        if record["treatment"] == "limited":
            env["PHASE0_L1_CPU_QUOTA_US"] = str(quota["docker_limited_quota_us"])
        command = ["bash", "scripts/l1_run.sh", frozen["measurement"]["device"], record["run"],
                   "--task", TASK, "--phase", "counter", "--capture", "timeline", "--compile", "--prewarm-variants",
                   "--protocol", "/work/protocol_frozen.json", "--threads", str(frozen["measurement"]["threads"]),
                   "--warmups", "1", "--repeats", "1", "--seeds", str(record["seed"]), "--methods", "adarep"]
        for name, value in frozen["controller"].items():
            if name != "horizon":
                command.extend((f"--{name.replace('_', '-')}", str(value)))
        record["exit_code"] = subprocess.run(command, cwd=ROOT, env=env).returncode
        dump(manifest, design)
    if any(row["exit_code"] for row in records):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
