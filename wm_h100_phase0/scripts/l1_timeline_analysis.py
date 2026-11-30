#!/usr/bin/env python3
"""Associate Walker NVTX controller ranges to actual GPU kernels using CUDA correlation IDs."""

import json
import sqlite3
from statistics import median

from l1_analyze import ROOT, RUNS, read_json, write_csv


TASK = "walker-walk"
FOLDER = ROOT / "analysis/bmk-l1-tdmpc2-adarep"
FORMAL = FOLDER / "formal"
TRACE_TAGS = ("formal-t1-steady-walker", "formal-t1-steady-check-walker")


def union_duration(intervals):
    duration = 0
    end = -1
    for left, right in sorted(intervals):
        duration += max(0, right - max(left, end))
        end = max(end, right)
    return duration


def modeled_dense(name):
    present = name.lower()
    return any(token in present for token in ("gemm", "gemv", "addmm", "matmul", "splitkreduce"))


def linked_activity(db, lower, upper, thread, kind):
    query = f"""
        SELECT activity.start, activity.end, activity.correlationId,
               {"names.value" if kind == "KERNEL" else "activity.bytes"}
        FROM CUPTI_ACTIVITY_KIND_{kind} activity
        {"JOIN StringIds names ON names.id=activity.demangledName" if kind == "KERNEL" else ""}
        WHERE activity.correlationId IN (
            SELECT correlationId FROM CUPTI_ACTIVITY_KIND_RUNTIME WHERE start>=? AND start<? AND globalTid=?)
        ORDER BY activity.start
    """
    return db.execute(query, (lower, upper, thread)).fetchall()


def analyze(tag, seed, selection):
    run = RUNS / selection["run"]
    trace = run / "trace.sqlite"
    if not trace.is_file():
        return [], []
    directory = run / "episodes"
    attempt_order = read_json(directory / "attempts.json")
    chosen = next(index for index, attempt in enumerate(attempt_order) if attempt[2] == "adarep")
    light_path = RUNS / f"formal-light-{TASK}" / "episodes" / f"{TASK}-{seed}-adarep-0"

    captures = []
    for _, repeat, method in attempt_order:
        prefix = f"{TASK}-{seed}-{method}"
        candidate = directory / f"{prefix}-{repeat}"
        reference = RUNS / f"formal-t0-{TASK}" / "episodes"
        t0_results = [read_json(path) for path in sorted(reference.glob(f"{prefix}-*/result.json"))]
        t0_times = [read_json(path)["service_e2e"] for path in sorted(reference.glob(f"{prefix}-*/h100_observations/episode.json"))]
        traced = read_json(candidate / "result.json")
        light = read_json(light_path.with_name(f"{prefix}-0") / "logical_ir/manifest.json")
        identity = read_json(candidate / "logical_ir/manifest.json")
        actual_e2e = read_json(candidate / "h100_observations/episode.json")["service_e2e"]
        captures.append({"seed": int(seed), "method": method, "t0_median_ns": median(t0_times), "t1_wall_ns": actual_e2e,
                         "relative_t1_wall_change": actual_e2e / median(t0_times) - 1,
                         "all_actions_match": all(r["action_sha256"] == traced["action_sha256"] for r in t0_results),
                         "logical_signature_matches_light": light["logical_signature"] == identity["logical_signature"],
                         "source": str(candidate.relative_to(ROOT))})

    records = []
    with sqlite3.connect(f"file:{trace}?mode=ro", uri=True) as db:
        for role in ("replan", "reuse"):
            step = selection["selected"][role]
            matches = db.execute("SELECT start,end,globalTid FROM NVTX_EVENTS WHERE text=? ORDER BY start",
                                 (f"phase0_act_{step}",)).fetchall()
            if len(matches) != len(attempt_order):
                raise ValueError(f"Ambiguous NVTX to episode match in {tag}, seed {seed}, step {step}")
            start, end, thread = matches[chosen]
            kernels = linked_activity(db, start, end, thread, "KERNEL")
            if not kernels:
                raise ValueError(f"No GPU kernel data in formal action {step}")
            copies = linked_activity(db, start, end, thread, "MEMCPY")
            kernel_ns = union_duration((left, right) for left, right, _, _ in kernels)
            dense_ns = union_duration((left, right) for left, right, _, name in kernels if modeled_dense(name))
            item = {"seed": int(seed), "role": role, "step": step, "nvtx_action_wall_ns": end - start,
                    "gpu_kernel_union_ns": kernel_ns,
                    "visible_dense_kernel_union_ns": dense_ns,
                    "visible_dense_kernel_busy_fraction": dense_ns / kernel_ns,
                    "visible_kernels": len(kernels), "correlated_copy_bytes": sum(entry[3] for entry in copies),
                    "gpu_busy_basis": "Union over CUDA kernels correlated to launches within the action NVTX range",
                    "opaque_kernel_name_count": len({name for _, _, _, name in kernels if not modeled_dense(name)}),
                    "sqlite": str(trace.relative_to(ROOT))}
            records.append(item)
    return records, captures


def main():
    result = []
    comparisons = []
    for tag in TRACE_TAGS:
        selection = read_json(FOLDER / f"{tag}.json")
        for seed, variant in selection.items():
            obs, overhead = analyze(tag, seed, variant)
            result.extend(obs)
            comparisons.extend(overhead)
    if not result:
        raise ValueError("No valid Nsight Systems traces")
    if not all(row["all_actions_match"] and row["logical_signature_matches_light"] for row in comparisons):
        raise ValueError("Heavy profiling changed at least one formal trajectory or logical signature")
    write_csv(FORMAL / "g2_coverage.csv", result, result[0].keys())
    write_csv(FORMAL / "g2_t1_overhead.csv", comparisons, comparisons[0].keys())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
