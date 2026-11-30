#!/usr/bin/env python3
"""Decompose the two existing unrestricted Walker Nsight Systems traces."""

from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
import csv
import sqlite3
from statistics import median

from l1_analyze import ROOT, RUNS, read_json
from l1_release_supplement import OUT, TASK, dump, load_episode, table
from l1_timeline_analysis import TRACE_TAGS, union_duration


def extract(db, choice, attempts):
    episodes = defaultdict(list)
    spans = db.execute("SELECT text,start,end,globalTid FROM NVTX_EVENTS WHERE text GLOB 'phase0_act_[0-9]*' ORDER BY start")
    for text, start, end, tid in spans:
        episodes[int(text.rsplit("_", 1)[1])].append((start, end, tid))
    if set(episodes) != set(range(500)) or any(len(item) != attempts for item in episodes.values()):
        raise ValueError("Unexpected number of recorded controller spans")
    actions = [episodes[step][choice] for step in range(500)]
    starts = [span[0] for span in actions]
    tid = actions[0][2]
    lower, upper = starts[0], actions[-1][1]

    def index(when):
        return bisect_right(starts, when) - 1

    phases = defaultdict(lambda: defaultdict(list))
    rows = db.execute("SELECT text,start,end FROM NVTX_EVENTS WHERE globalTid=? AND start>=? AND "
                      "text IN ('phase0_env_step','phase0_monitor','phase0_plan','phase0_predict_plan') ORDER BY start",
                      (tid, lower))
    for tag, begin, end in rows:
        step = index(begin)
        if step < 0 or (step == 499 and begin >= upper and tag != "phase0_env_step"):
            continue
        if step == 499 and tag == "phase0_env_step" and phases[step][tag]:
            break
        phases[step][tag].append((begin, end))
    kernels = defaultdict(list)
    launch = defaultdict(list)
    sync = defaultdict(list)
    submit = defaultdict(int)
    runtimes = db.execute("SELECT r.start,r.end,s.value,k.start,k.end FROM CUPTI_ACTIVITY_KIND_RUNTIME r "
                          "JOIN StringIds s ON s.id=r.nameId LEFT JOIN CUPTI_ACTIVITY_KIND_KERNEL k "
                          "ON k.correlationId=r.correlationId WHERE r.globalTid=? AND r.start>=? AND r.start<? ORDER BY r.start",
                          (tid, lower, upper))
    previous_api = None
    for start, end, name, kstart, kend in runtimes:
        step = index(start)
        if step < 0 or start >= actions[step][1]:
            continue
        if kstart is not None:
            kernels[step].append((kstart, kend))
        api = (start, end, name)
        if api == previous_api:
            continue
        previous_api = api
        if "Launch" in name:
            launch[step].append((start, end))
            submit[step] += 1
        if "Synchronize" in name:
            sync[step].append((start, end))
    if not all(kernels[step] for step in range(500)):
        raise ValueError("At least one controller span has no correlated GPU kernel")
    return actions, phases, kernels, launch, sync, submit


def action_metrics(capture, step):
    actions, phases, kernels, launch, sync, submit = capture
    start, end, _ = actions[step]
    busy = union_duration(kernels[step])
    envelope = max(b for _, b in kernels[step]) - min(a for a, _ in kernels[step])
    return {"action_wall_ns": end - start, "gpu_kernel_union_ns": busy,
            "gpu_between_first_and_last_kernel_gaps_ns": envelope - busy,
            "launch_calls": submit[step], "host_launch_api_wall_ns": union_duration(launch[step]),
            "host_sync_api_wall_ns": union_duration(sync[step]),
            "host_monitor_nvtx_ns": union_duration(phases[step]["phase0_monitor"]),
            "planner_nvtx_ns": union_duration(phases[step]["phase0_plan"]),
            "forecast_nvtx_ns": union_duration(phases[step]["phase0_predict_plan"]),
            "environment_nvtx_ns": union_duration(phases[step]["phase0_env_step"]),
            "kernels": len(kernels[step])}


def equal_work_windows(windows):
    index = {(row["seed"], row["start"], row["length"]): row for row in windows}
    comparable = []
    with (OUT / "equal_work_pairs.csv").open() as stream:
        for pair in csv.DictReader(stream):
            if pair["match"] != "same_seed" or int(pair["adjacent_pair_delta"]) < 2:
                continue
            low, high = (index.get(tuple(map(int, (pair[f"{side}_seed"], pair[f"{side}_start"], pair["length"]))))
                         for side in ("low", "high"))
            if low is None or high is None:
                continue
            comparable.append({"seed": low["seed"], "length": low["length"], "low_start": low["start"], "high_start": high["start"],
                               "replan_count": int(pair["replan_count"]), "adjacent_pair_delta": int(pair["adjacent_pair_delta"]),
                               "low_gpu_busy_ns": low["gpu_busy_ns"], "high_gpu_busy_ns": high["gpu_busy_ns"],
                               "gpu_busy_change": high["gpu_busy_ns"] / low["gpu_busy_ns"] - 1,
                               "low_kernel_count": low["kernel_count"], "high_kernel_count": high["kernel_count"],
                               "source": low["source"]})
    table(OUT / "normal_trace_equal_work_pairs.csv", comparable)
    return comparable


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    matched, windows = [], []
    for tag in TRACE_TAGS:
        for seed, selection in read_json(OUT.parent / f"{tag}.json").items():
            run = RUNS / selection["run"]
            attempts = read_json(run / "episodes/attempts.json")
            choice = next(i for i, row in enumerate(attempts) if row[2] == "adarep")
            reference_dir = (ROOT / selection["source"]).parent
            reference = load_episode(reference_dir)
            reference["signature"] = read_json(reference_dir / "logical_ir/manifest.json")["logical_signature"]
            load_episode(run / "episodes" / f"{TASK}-{seed}-adarep-{attempts[choice][1]}", reference)
            trace = run / "trace.sqlite"
            with closing(sqlite3.connect(f"file:{trace}?mode=ro", uri=True)) as db:
                capture = extract(db, choice, len(attempts))
            actions, _, kernels, _, _, _ = capture
            evidence = str(trace.relative_to(ROOT))
            for role in ("replan", "reuse"):
                step = selection["selected"][role]
                matched.append({"seed": int(seed), "role": role, "step": step, **action_metrics(capture, step), "source": evidence})
            for length in (50, 100):
                for start in range(0, 500, length):
                    end = start + length
                    window = [span for i in range(start, end) for span in kernels[i]]
                    windows.append({"seed": int(seed), "start": start, "length": length, "gpu_busy_ns": union_duration(window),
                                    "kernel_count": len(window), "controller_nvtx_ns": sum(b-a for a,b,_ in actions[start:end]),
                                    "source": evidence})
    table(OUT / "normal_trace_matched_actions.csv", matched)
    table(OUT / "normal_trace_gpu_busy_windows.csv", windows)
    equal = equal_work_windows(windows)
    measures = tuple(key for key in matched[0] if key.endswith("_ns") or key in {"launch_calls", "kernels"})
    summary = {"scope": "Two existing unrestricted H100 traces, compared with the original formal trajectory. Separate two-condition traces are indexed in quota_timeline_summary.json.",
               "overlap": "GPU union, CUDA API wall times and NVTX phases overlap and cannot be added.",
               "equal_work_gpu_pairs": equal,
               "window_count": len(windows), "by_role": {role: {key: median(row[key] for row in matched if row["role"] == role)
                                                             for key in measures} for role in ("replan", "reuse")}}
    dump(OUT / "normal_trace_summary.json", summary)
    print(summary)


if __name__ == "__main__":
    main()
