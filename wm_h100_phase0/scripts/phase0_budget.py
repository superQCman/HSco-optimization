#!/usr/bin/env python3
"""Count H100 reservation intervals from per-run evidence and fixed phase budgets."""

import csv
import re
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
H100 = "GPU-efc78b27-676b-cac1-8664-2244f5fddc5c"
GROUPS = {"public": 2, "bmk-l1-tdmpc2-adarep": 5, "bmk-l2-cosmos-worldcache": 12, "bmk-l3": 5}
STAMP = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00) (starting|finished) ", re.M)


def timestamp(path):
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)


def intervals():
    for folder in sorted((ROOT / "platform").glob("calibration.*")):
        before, after = folder / "gpu_before.csv", folder / "gpu_after.csv"
        if before.is_file() and after.is_file():
            yield "public", folder, timestamp(before), timestamp(after), "gpu_before_after_mtime"
    for before in sorted((ROOT / "runs").glob("*/*/gpu_before.csv")):
        folder = before.parent
        after = folder / "gpu_after.csv"
        log = folder / "host.log"
        if not after.is_file():
            continue
        if log.is_file() and "is in use" in log.read_text(errors="replace")[:1500]:
            continue
        exact = {}
        if log.is_file():
            for instant, marker in STAMP.findall(log.read_text(errors="replace")):
                exact[marker] = datetime.fromisoformat(instant)
        yield (folder.parent.name, folder, exact.get("starting", timestamp(before)),
               exact.get("finished", timestamp(after)),
               "host_start_end" if len(exact) == 2 else "host_start_and_gpu_snapshot_mtime")


def main():
    charged = dict.fromkeys(GROUPS, 0.0)
    rows = []
    for group, path, begin, end, basis in intervals():
        seconds = max(0, (end - begin).total_seconds())
        budget_group = "bmk-l3" if group.startswith("bmk-l3-") else group
        charged[budget_group] += seconds / 3600
        rows.append({"record_type": "allocation", "benchmark": group, "evidence": str(path.relative_to(ROOT)),
                     "gpu": H100, "gpu_count": 1, "allocated_at_utc": begin.isoformat(), "released_at_utc": end.isoformat(),
                     "allocation_seconds": round(seconds, 2), "used_gpu_hours": round(seconds / 3600, 5),
                     "suggested_budget_gpu_hours": GROUPS[budget_group], "measurement_basis": basis})
    for group, budget in GROUPS.items():
        rows.append({"record_type": "subtotal", "benchmark": group, "used_gpu_hours": round(charged[group], 5),
                     "suggested_budget_gpu_hours": budget,
                     "measurement_basis": "GPU reservation wall time including warmup and profiling"})
    rows.append({"record_type": "overall", "benchmark": "phase0", "used_gpu_hours": round(sum(charged.values()), 5),
                 "suggested_budget_gpu_hours": sum(GROUPS.values()),
                 "measurement_basis": "No charge while downloading or doing CPU-only checks"})
    with (ROOT / "budget.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
