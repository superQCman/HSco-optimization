#!/usr/bin/env python3
"""Verify and compare the new same-trajectory CPU-quota timelines."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
from statistics import median

from l1_release_supplement import FORMAL, OUT, ROOT, RUNS, TASK, dump, load_episode, read_json, table
from l1_g3_analyze import verify_cpu
from l1_release_timeline import TRACE_TAGS, action_metrics, extract


def co_resident(path):
    lines = path.read_text().splitlines()
    active = []
    for line in lines[3:]:
        field = line.split(",", 1)[0].strip()
        if field.isdecimal():
            active.append(int(field))
    return len(active)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("design", type=Path)
    args = parser.parse_args()
    requested = read_json(args.design)
    quota = read_json(FORMAL / "g3_design.json")
    steps_by_seed = {}
    for tag in TRACE_TAGS:
        steps_by_seed.update(read_json(OUT.parent / f"{tag}.json"))
    results, state = [], []
    for item in requested["runs"]:
        seed, treatment = item["seed"], item["treatment"]
        if item.get("exit_code") != 0:
            continue
        run = RUNS / item["run"]
        reference = RUNS / f"formal-light-{TASK}/episodes/{TASK}-{seed}-adarep-0"
        expected = load_episode(reference)
        expected["signature"] = read_json(reference / "logical_ir/manifest.json")["logical_signature"]
        result = load_episode(run / f"episodes/{TASK}-{seed}-adarep-0", expected)
        cpu = read_json(run / "episodes/cpu_intervention.json")
        changes = verify_cpu(cpu["before"], cpu["after"], quota, treatment)
        trace = run / "trace.sqlite"
        with closing(sqlite3.connect(f"file:{trace}?mode=ro", uri=True)) as db:
            observed = extract(db, 0, 1)
        state.append({"seed": seed, "treatment": treatment, "run": item["run"], "cpu": changes,
                      "profiles_service_e2e_ns": result["timing"]["service_e2e"],
                      "other_gpu_processes_before": co_resident(run / "gpu_before.csv"),
                      "other_gpu_processes_after": co_resident(run / "gpu_after.csv")})
        for role in ("replan", "reuse"):
            step = steps_by_seed[str(seed)]["selected"][role]
            results.append({"seed": seed, "treatment": treatment, "role": role, "step": step,
                            **action_metrics(observed, step), "source": str(trace.relative_to(ROOT))})
    pairs = {(row["seed"], row["role"], row["treatment"]): row for row in results}
    deltas = []
    for row in results:
        if row["treatment"] != "base":
            continue
        limited = pairs.get((row["seed"], row["role"], "limited"))
        if limited:
            fields = [key for key in row if key.endswith("_ns") or key in ("launch_calls", "kernels")]
            deltas.append({"seed": row["seed"], "role": row["role"],
                           **{f"extra_{key}": limited[key] - row[key] for key in fields}})
    summary = {"scope": "Two fixed seeds, matched original action and logical signatures, one trace per condition. Resource-limit scheduling applies to the app and profiler.",
               "gpu_snapshot_scope": "Before/after snapshots identify other GPU processes only at their sample times.",
               "matched_pairs": len(deltas), "runs": state,
               "median_deltas_by_role": {role: {key: median(r[key] for r in deltas if r["role"] == role)
                                                for key in deltas[0] if key.startswith("extra_")}
                                         for role in ("replan", "reuse")} if deltas else {}}
    table(OUT / "quota_timeline_matched_actions.csv", results)
    table(OUT / "quota_timeline_deltas.csv", deltas)
    dump(OUT / "quota_timeline_summary.json", summary)
    print(summary)
    if len(deltas) != 4:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
