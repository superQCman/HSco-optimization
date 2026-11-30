#!/usr/bin/env python3
"""Record the CPU controls and throttling of this container around a Walker run."""

import json
import os
import runpy
import sys
from pathlib import Path


def cpu_state():
    root = Path("/sys/fs/cgroup")
    if (root / "cpu.max").is_file():
        maximum, period = (root / "cpu.max").read_text().split()
        quota = -1 if maximum == "max" else int(maximum)
        stats_file = root / "cpu.stat"
    else:
        cpu = root / "cpu"
        quota = int((cpu / "cpu.cfs_quota_us").read_text())
        period = int((cpu / "cpu.cfs_period_us").read_text())
        stats_file = cpu / "cpu.stat"
    stats = {key: int(value) for key, value in (line.split() for line in stats_file.read_text().splitlines())}
    return {"affinity": sorted(os.sched_getaffinity(0)), "quota_us": quota, "period_us": int(period), "stats": stats}


def main():
    output = Path(sys.argv[sys.argv.index("--output") + 1])
    before = cpu_state()
    try:
        runpy.run_path(str(Path(__file__).with_name("l1_episode.py")), run_name="__main__")
    finally:
        output.mkdir(parents=True, exist_ok=True)
        result = {"before": before, "after": cpu_state()}
        (output / "cpu_intervention.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
