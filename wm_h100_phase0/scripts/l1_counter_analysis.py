#!/usr/bin/env python3
"""Check Walker action-level DRAM measurements against the frozen logical trace."""

import csv
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from statistics import median

from l1_analyze import ROOT, RUNS, read_json, read_jsonl, write_csv


TASK = "walker-walk"
ANALYSIS = ROOT / "analysis/bmk-l1-tdmpc2-adarep"
FORMAL = ANALYSIS / "formal"
FIELDS = "dram__bytes_read.sum", "dram__bytes_write.sum"
UNITS = {"byte": 1, "Kbyte": 1000, "Mbyte": 1000000, "Gbyte": 1000000000}
RUN_LABELS = ("formal-t2-app-range-walker", "formal-t2-app-range-check-walker")


def read_counters(path):
    source = list(csv.DictReader(path.open()))
    units = {key: UNITS[source[0][key]] for key in FIELDS}
    for row in source[1:]:
        nvtx = next(value for key, value in row.items() if "Push/Pop_Range" in key)
        step = int(re.search(r"phase0_act_(\d+)", nvtx).group(1))
        read, write = [int(Decimal(row[key]) * units[key]) for key in FIELDS]
        yield row["ID"], step, read, write


def summarize_run(seed, variant):
    folder = RUNS / variant["run"]
    observed = folder / "counters.csv"
    if not observed.is_file():
        return None
    stages = variant["selected"]
    expected = {stages[role]: role for role in ("replan", "reuse")}
    light = RUNS / f"formal-light-{TASK}" / "episodes" / f"{TASK}-{seed}-adarep-0"
    demands = defaultdict(int)
    for op in read_jsonl(light / "logical_ir/operators.jsonl"):
        if op["logical_flops"] is not None:
            demands[int(op["op_id"].rsplit(":", 1)[1])] += op["logical_flops"]
    logical_signature = read_json(light / "logical_ir/manifest.json")["logical_signature"]
    expected_actions = read_json(light / "result.json")["action_sha256"]
    runs = list((folder / "episodes").glob(f"process-*/{TASK}-{seed}-adarep-*/logical_ir/manifest.json"))
    passed = len(runs) >= 2
    for manifest in runs:
        actual_sig = read_json(manifest)["logical_signature"]
        actual_actions = read_json(manifest.parents[1] / "result.json")["action_sha256"]
        passed &= (actual_sig, actual_actions) == (logical_signature, expected_actions)
    counts = Counter()
    rows = []
    for range_id, step, read, write in read_counters(observed):
        role = expected[step]
        repeat = counts[role]
        counts[role] += 1
        rows.append({"benchmark": "BMK-L1", "task": TASK, "seed": int(seed), "role": role, "step": step,
                     "run_id": variant["run"], "repeat": repeat, "ncu_range_id": range_id, "matched_window": stages["window"],
                     "cursor": stages["cursor"], "hbm_device_read_bytes": read, "hbm_device_write_bytes": write,
                     "modeled_dense_linear_flops": demands[step],
                     "flops_per_actual_hbm_byte_partial": demands[step] / (read + write) if read + write else None,
                     "all_action_and_logical_signatures_match": passed, "raw": str(observed.relative_to(ROOT))})
    if counts != Counter(replan=2, reuse=2) or not passed:
        raise ValueError(f"Unexpected T2 trace replay or range count for {variant['run']}")
    return rows


def main():
    all_rows = []
    for tag in RUN_LABELS:
        variants = read_json(ANALYSIS / f"{tag}.json")
        for seed, variant in variants.items():
            rows = summarize_run(seed, variant)
            if rows is not None:
                all_rows += rows
    if not all_rows:
        raise ValueError("There are no checked action-range counters")
    write_csv(FORMAL / "g2_hbm.csv", all_rows, all_rows[0].keys())
    per_path = defaultdict(list)
    for row in all_rows:
        per_path[row["role"]].append(row)
    read = "hbm_device_read_bytes"
    write = "hbm_device_write_bytes"
    counters = {role: {"read_bytes_median": median(row[read] for row in rows),
                       "write_bytes_median": median(row[write] for row in rows),
                       "total_bytes_median": median(row[read] + row[write] for row in rows),
                       "runs": len(rows)} for role, rows in per_path.items()}
    timeline = FORMAL / "g2_coverage.csv"
    dense_coverage = list(csv.DictReader(timeline.open())) if timeline.is_file() else []
    seed_count = len({row["seed"] for row in all_rows})
    if dense_coverage:
        covered = [float(row["visible_dense_kernel_busy_fraction"]) for row in dense_coverage if row["role"] == "replan"]
        time_coverage_reason = (f"应用范围的 HBM 已验证。重规划区间密集线性清晰对应的 GPU busy 占比为 "
                                f"{min(covered):.1%}–{max(covered):.1%}，低于 90% 建模目标。")
    else:
        time_coverage_reason = "已验证匹配 action 区间的真实 HBM，尚缺覆盖验证及各算子族的 GPU busy 归因。"
    profile = {
        "source_kind": "actual_h100_ncu_dram_command_line_metrics",
        "scope": "Two frozen natural action ranges, same cursor and 50-step band in each seed, NCU 2025.1 application range replay",
        "independent_seeds": sorted({row["seed"] for row in all_rows}),
        "range_repeats_per_branch_per_seed": 2,
        "per_path": counters,
        "reuse_relative_hbm_saved": 1 - counters["reuse"]["total_bytes_median"] / counters["replan"]["total_bytes_median"],
        "confidence_interval": None,
        "confidence_interval_reason": f"Only {seed_count} preregistered Walker training seeds are profiled. Ranges and repeats are not independent.",
        "all_action_and_logical_signatures_match": True,
        "covers_full_episode_hbm": False,
        "per_range_t1_coverage": dense_coverage,
        "walker_g2_status": "inconclusive",
        "walker_g2_reason": time_coverage_reason,
    }
    extension = FORMAL / "g2_extended_operator_coverage.json"
    if extension.is_file():
        audit = read_json(extension)
        coverage = audit["runtime_coverage"]
        demand = audit["analytic_components"]
        counter_keys = {(row["seed"], row["role"], row["step"]) for row in all_rows}
        coverage_keys = {(row["seed"], row["role"], row["step"]) for row in coverage}
        if counter_keys != coverage_keys or not all(row["shape_audit"]["all_counts_match_semantic_model"] for row in demand):
            raise ValueError("The extended audit does not match the frozen counter ranges")
        by_role = {role: [row["fraction"] for row in coverage if row["role"] == role] for role in counters}
        quality = read_json(FORMAL / "summary.json")
        spec = read_json(ROOT / "protocol_frozen.json")["BMK-L1"]
        latency = quality["matched_natural_controller_time_saved"]["by_task"][TASK]
        return_delta = quality["paired_method_effects"]["adarep_normalized_return_change"]["by_task"][TASK]
        covers_threshold = min(min(values) for values in by_role.values()) >= 0.90
        timing_passes = latency["estimate"] >= spec["effect"]["time_minimum"] and latency["ci_95"][0] > 0
        quality_passes = return_delta["ci_95"][0] >= -spec["quality"]["max_absolute_mean_drop_by_task"]
        modeled = {role: median(row["logical_ordinary_flops"] for row in demand if row["role"] == role) for role in counters}
        computation_change = 1 - modeled["reuse"] / modeled["replan"]
        if covers_threshold and timing_passes and quality_passes and min(computation_change, profile["reuse_relative_hbm_saved"]) >= spec["effect"]["work_or_hbm_minimum"]:
            profile["walker_g2_status"] = "pass"
            profile["walker_g2_reason"] = (f"匹配动作的模型覆盖为重规划 {min(by_role['replan']):.2%}–{max(by_role['replan']):.2%}，"
                                           f"复用 {min(by_role['reuse']):.2%}。控制器耗时、逻辑运算量与真机 HBM 读写均达到效应门槛。")
        profile.update(extended_range_coverage=coverage, extended_demand_source=str(extension.relative_to(ROOT)),
                       reuse_relative_modeled_flops_saved=computation_change)
    (FORMAL / "counter_summary.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(profile, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
