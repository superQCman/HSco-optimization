#!/usr/bin/env python3
"""Run the frozen per-task measurement matrices on one H100."""

import argparse
import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", choices=("t0", "light"), required=True)
    args = parser.parse_args()
    protocol = json.loads((ROOT / "protocol_frozen.json").read_text())["BMK-L1"]
    common = protocol["measurement"]
    policy = protocol["controller"]
    count = common["t0_repetitions" if args.capture == "t0" else "light_repetitions"]
    for task in protocol["tasks"]:
        label = f"formal-{args.capture}-{task}"
        cmd = ["bash", str(ROOT / "scripts/l1_run.sh"), common["device"], label, "--task", task, "--phase", "formal",
               "--protocol", "/work/protocol_frozen.json", "--capture", args.capture, "--seeds",
               *map(str, protocol["seeds"]), "--repeats", str(count), "--compile", "--prewarm-variants",
               "--threads", str(common["threads"]), "--warmups", str(common["complete_episode_warmups_per_method"]),
               "--methods", *common["methods"]]
        for field in ("interval", "epsilon0", "alpha_delta", "alpha_l", "gamma", "window"):
            cmd.extend((f"--{field.replace('_', '-')}", str(policy[field])))
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
