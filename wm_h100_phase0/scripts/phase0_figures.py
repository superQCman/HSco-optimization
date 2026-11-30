#!/usr/bin/env python3
"""Render figures from the saved Phase 0 evidence and save the exact plot inputs."""

import argparse
import csv
import json
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / "analysis/bmk-l1-tdmpc2-adarep"
OUT = ROOT / "figures"


def write_csv(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def finish(fig, name):
    fig.tight_layout(pad=1.7)
    for extension in ("svg", "pdf", "png"):
        fig.savefig(OUT / f"{name}.{extension}", dpi=200, bbox_inches="tight")
    plt.close(fig)


def natural(label, summary_dir):
    with (summary_dir / "g1_path_distribution.csv").open() as stream:
        trials = list(csv.DictReader(stream))
    if not trials:
        return
    fig, (distribution, timeline) = plt.subplots(2, 1, figsize=(10.6, 6.2), height_ratios=[3, 2])
    tasks = sorted({row["task"] for row in trials})
    marker = {"reuse_suffix": ("Reuse", "#93AAB9", "."),
              "deviation_exceeded": ("Deviation-triggered replan", "#C6472F", "o"),
              "plan_exhausted": ("Plan exhausted", "#254A75", "|"),
              "episode_reset": ("Initial plan", "#66518C", "s")}
    trace_rows = []
    for task_index, task in enumerate(tasks):
        rows = sorted((row for row in trials if row["task"] == task), key=lambda row: int(row["seed"]))
        spread = max(1, len(rows) - 1)
        for i, row in enumerate(rows):
            distribution.scatter(task_index + (i / spread - 0.5) * 0.35, 100 * float(row["early_fraction"]),
                                 color="#216B74", s=36, alpha=0.8, zorder=3)
        sample = rows[0]
        run = ROOT / "runs/bmk-l1-tdmpc2-adarep" / sample["run"] / "episodes"
        path = next(run.glob(f"{task}-{sample['seed']}-adarep-*/logical_ir/decisions.jsonl"))
        with path.open() as stream:
            decisions = [json.loads(line) for line in stream][:120]
        for step, event in enumerate(decisions):
            trace_rows.append({"task": task, "seed": sample["seed"], "step": step, "trigger": event["trigger"],
                               "source": str(path.relative_to(ROOT))})
        for reason, (name, color, shape) in marker.items():
            points = [step for step, event in enumerate(decisions) if event["trigger"] == reason]
            timeline.scatter(points, [task_index] * len(points), color=color, marker=shape, s=24,
                             label=name if task_index == 0 else "_nolegend_")

    distribution.axhline(10, lw=1.0, ls="--", color="#A45343", label="G1 minority-path threshold")
    distribution.set_xticks(range(len(tasks)), tasks)
    distribution.set_xlim(-0.5, len(tasks) - 0.5)
    distribution.set_ylabel("Early replans / eligible steps (%)")
    distribution.set_title(f"Natural replanning in fixed-policy AdaReP ({label})", loc="left", weight="bold")
    distribution.legend(frameon=False, loc="upper right")
    distribution.grid(axis="y", alpha=0.19)
    timeline.set_yticks(range(len(tasks)), tasks)
    timeline.set_xlabel("Environment step (first 120 steps of first seed per task)")
    timeline.set_ylim(-0.45, len(tasks) - 0.55 if len(tasks) > 1 else 0.45)
    timeline.legend(frameon=False, ncol=4, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, 1.23))
    finish(fig, "Fig1_L1_natural_replanning")
    write_csv(OUT / "Fig1_L1_trial_input.csv", trials)
    write_csv(OUT / "Fig1_L1_timeline_input.csv", trace_rows)


def effects(label, summary):
    relation = summary["paired_method_effects"]
    metric_specs = (
        ("service_ms_saved", "Service time"), ("dynamics_calls_saved", "Dynamics calls"),
        ("dynamics_rows_saved", "Predicted state rows"), ("replans_saved", "Planner invocations"),
    )
    rows = []
    fig, axis = plt.subplots(figsize=(9.5, 4.6))
    palette = {"fixed": "#6688AC", "adarep": "#D26A4C"}
    for method_idx, method in enumerate(("fixed", "adarep")):
        offset = (method_idx - 0.5) * 0.31
        for i, (key, display) in enumerate(metric_specs):
            metric = relation.get(f"{method}_{key}", {})
            if metric.get("estimate") is None:
                continue
            value = 100 * metric["estimate"]
            ci = metric["ci_95"]
            row = {"method": method, "metric": key, "estimate_percent": value,
                   "ci95_low_percent": None if ci is None else ci[0] * 100,
                   "ci95_high_percent": None if ci is None else ci[1] * 100,
                   "independent_pairs": metric["n"]}
            rows.append(row)
            axis.bar(i + offset, value, width=0.28, color=palette[method],
                     label=("Fixed interval" if method == "fixed" else "AdaReP") if i == 0 else "_nolegend_")
            if ci is not None:
                axis.errorbar(i + offset, value, yerr=[[max(0, value - ci[0] * 100)], [max(0, ci[1] * 100 - value)]],
                              color="#202931", lw=1.2, capsize=3)
    if rows:
        axis.set_xticks(range(len(metric_specs)), [pair[1] for pair in metric_specs])
        axis.set_ylabel("Reduction vs. paired stepwise baseline (%)")
        axis.set_title(f"Full-episode TD-MPC2 results ({label})", loc="left", weight="bold")
        axis.axhline(0, color="#414A52", lw=0.9)
        axis.grid(axis="y", alpha=0.19)
        axis.legend(frameon=False)
        finish(fig, "Fig2_L1_paired_method_effects")
        write_csv(OUT / "Fig2_L1_effects_input.csv", rows)


def quality(summary):
    metrics = summary["paired_method_effects"]
    series = (("adarep_service_ms_saved", "Service time reduction (%)", "#1A6B73"),
              ("adarep_normalized_return_change", "Normalized return change (pp)", "#B74C35"))
    tasks = list(metrics[series[0][0]]["by_task"])
    rows = []
    fig, axes = plt.subplots(1, 2, figsize=(10.1, 3.4), sharey=True)
    for panel, (metric, title, color) in zip(axes, series):
        for index, task in enumerate(tasks):
            entry = metrics[metric]["by_task"][task]
            effect = entry["estimate"] * 100
            interval = [value * 100 for value in entry["ci_95"]] if entry.get("ci_95") else [None, None]
            rows.append({"task": task, "metric": metric, "effect": effect, "ci95_low": interval[0],
                         "ci95_high": interval[1], "independent_pairs": entry["n"]})
            panel.plot(effect, index, "o", color=color, zorder=3)
            if interval[0] is not None:
                panel.hlines(index, *interval, color=color, lw=1.6)
        panel.set_xlabel(title)
        panel.grid(axis="x", alpha=0.21)
        panel.axvline(0, color="#69757A", lw=0.8)
    axes[0].set_yticks(range(len(tasks)), tasks)
    axes[0].set_ylim(len(tasks) - 0.5, -0.5)
    axes[1].axvline(-5, color="#915546", ls="--", lw=1.1, label="Quality threshold")
    axes[1].legend(frameon=False, loc="upper right", fontsize=8)
    fig.suptitle("AdaReP service time and controller quality by task", x=0.03, ha="left", weight="bold")
    finish(fig, "Fig2_L1_quality_and_time")
    write_csv(OUT / "Fig2_L1_quality_and_time_input.csv", rows)


def hbm(summary_dir):
    counters = summary_dir / "g2_hbm.csv"
    if not counters.is_file():
        return
    rows = list(csv.DictReader(counters.open()))
    if len({row["seed"] for row in rows}) < 2:
        return
    fig, axes = plt.subplots(1, 2, figsize=(9.3, 3.7), sharey=True)
    for panel, direction in zip(axes, ("read", "write")):
        field = f"hbm_device_{direction}_bytes"
        for index, role in enumerate(("reuse", "replan")):
            matched = [row for row in rows if row["role"] == role]
            for point, row in enumerate(sorted(matched, key=lambda r: (r["seed"], r["repeat"]))):
                panel.scatter(index + (point - (len(matched) - 1) / 2) * 0.11, int(row[field]) / 1e6,
                              c="#236C72" if row["seed"] == "101" else "#AD553D", s=39,
                              label=f"Seed {row['seed']}" if index == 0 and row["repeat"] == "0" else "_nolegend_")
        panel.set_xticks([0, 1], ["Reuse", "Replan"])
        panel.set_yscale("log")
        panel.set_title(f"Device DRAM {direction}s", loc="left")
        panel.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("HBM traffic per action (MB, log scale)")
    axes[0].legend(frameon=False, loc="upper left", fontsize=8)
    fig.suptitle("Walker matched action ranges on H100", x=0.03, ha="left", weight="bold")
    finish(fig, "Fig2_L1_action_hbm")
    write_csv(OUT / "Fig2_L1_action_hbm_input.csv", rows)


def action_demand(summary_dir):
    table = summary_dir / "g2_extended_action_demand.csv"
    if not table.is_file():
        return
    raw = list(csv.DictReader(table.open()))
    fig, (counts, intensity) = plt.subplots(1, 2, figsize=(10.1, 3.9))
    groups = ("reuse", "replan")
    colors = {"reuse": "#2D7880", "replan": "#B3533B"}
    metrics = (("logical_ordinary_flops", "Ordinary FLOPs"), ("logical_read_bytes", "Read bytes"),
               ("logical_write_bytes", "Write bytes"))
    for group_index, role in enumerate(groups):
        subset = [row for row in raw if row["role"] == role]
        values = [median(float(row[field]) for row in subset) for field, _ in metrics]
        offsets = [index + (group_index - 0.5) * 0.35 for index in range(len(metrics))]
        counts.bar(offsets, values, width=0.32, color=colors[role], label=role.capitalize())
        for index, basis in enumerate(("logical", "hbm")):
            values = [float(row[f"{basis}_arithmetic_intensity_flops_per_byte"]) for row in subset]
            intensity.scatter([index + (group_index - 0.5) * 0.14] * len(values), values,
                              color=colors[role], s=37, edgecolor="white", linewidth=0.45, zorder=3)
    counts.set_xticks(range(len(metrics)), [label for _, label in metrics])
    counts.set_title("Modeled demand per action", loc="left")
    counts.set_ylabel("FLOPs or bytes (log scale)")
    counts.set_yscale("log")
    counts.legend(frameon=False, loc="upper right", fontsize=8)
    intensity.set_xticks([0, 1], ["Logical read + write", "Measured HBM read + write"])
    intensity.set_xlim(-0.45, 1.45)
    intensity.set_title("Arithmetic intensity by byte source", loc="left")
    intensity.set_ylabel("Modeled FLOPs per byte (log scale)")
    intensity.set_yscale("log")
    for axis in counts, intensity:
        axis.grid(axis="y", alpha=0.22)
    fig.suptitle("Computational demand of two matched Walker action ranges", x=0.03, ha="left", weight="bold")
    finish(fig, "Fig2_L1_action_demand")
    write_csv(OUT / "Fig2_L1_action_demand_input.csv", raw)


def resource_sensitivity(summary_dir):
    path = summary_dir / "g3_summary.json"
    if not path.is_file():
        return
    summary = json.loads(path.read_text())
    effects = summary["effect_fraction"]
    rows = []
    fig, (calibration, responses) = plt.subplots(1, 2, figsize=(10.4, 3.8))
    axes = summary["non_cpu_service_calibration"]
    for index, key in enumerate(("cpu", "gemm", "triad")):
        effect = 100 * axes[key]
        calibration.barh(index, effect, color="#286C76", height=0.53)
        calibration.text(effect, index - 0.33, f"{effect:+.2f}%", va="center", ha="left", fontsize=8)
        rows.append({"metric": key, "relative_change_pct": effect, "ci95_low_pct": None, "ci95_high_pct": None,
                     "source": "g3_calibration.csv"})
    calibration.set_yticks(range(3), ("CPU calculation", "GPU GEMM", "GPU triad"))
    calibration.set_xlim(-68, 16)
    calibration.set_ylim(2.55, -0.62)
    calibration.set_xlabel("Measured service change (%)")
    calibration.set_title("Resource calibration", loc="left")
    comparisons = (("replan_action_ns", "Replan action"), ("reuse_action_ns", "Reuse action"),
                   ("service_e2e_ns", "Full episode"), ("delta_replan_minus_reuse", "Replan − reuse (pp)"))
    for index, (key, _) in enumerate(comparisons):
        data = effects[key]
        center = 100 * data["estimate"]
        low, high = (100 * value for value in data["ci_95"])
        responses.hlines(index, low, high, linewidth=1.7, color="#A14D37")
        responses.plot(center, index, "o", color="#A14D37")
        rows.append({"metric": key, "relative_change_pct": center, "ci95_low_pct": low, "ci95_high_pct": high,
                     "source": "g3_sensitivity.csv"})
    responses.set_yticks(range(len(comparisons)), [label for _, label in comparisons])
    responses.set_ylim(len(comparisons) - 0.45, -0.50)
    responses.set_xlabel("Latency change (%) or change difference (pp)")
    responses.set_title(f"Matched episodes, {len(summary['independent_seeds'])} seeds", loc="left")
    for axis in calibration, responses:
        axis.axvline(0, color="#576673", lw=0.85)
        axis.grid(axis="x", alpha=0.2)
    fig.suptitle("Walker with a measured CPU quota on the H100 host", x=0.03, ha="left", weight="bold")
    finish(fig, "Fig3_L1_CPU_quota")
    write_csv(OUT / "Fig3_L1_CPU_quota_input.csv", rows)


def prosim():
    table = ROOT / "analysis/bmk-l3-prosim/pilot-v1/scene_metrics.csv"
    if not table.is_file():
        return
    samples = sorted(csv.DictReader(table.open()), key=lambda row: int(row["effective_sparse_edge_instances"]))
    graph = []
    fig, (edges, timeline) = plt.subplots(1, 2, figsize=(10.9, 4.3))
    for index, sample in enumerate(samples):
        scene = sample["scene_id"]
        edges.scatter(index, int(sample["effective_sparse_edge_instances"]) / 1e6, color="#236C72", s=34)
        path = ROOT / sample["evidence"] / "light/logical_ir/attention.jsonl"
        events = {}
        for row in map(json.loads, path.open()):
            step = row["logical_step"]
            events[step] = events.get(step, 0) + row["edge_count"]
        sequence = sorted(events.items())
        line = timeline.plot([step for step, _ in sequence], [count / 1e3 for _, count in sequence],
                             color="#ADC4C2", alpha=0.65, lw=1.15)[0]
        if index in (0, len(samples) - 1):
            line.set_color("#A3513D" if index == 0 else "#21616B")
            line.set_alpha(1.0)
            line.set_label(scene)
        graph.extend({"scene_id": scene, "logical_tick": step, "effective_edges": count,
                      "source": str(path.relative_to(ROOT))} for step, count in sequence)
    edges.set_title("All 12 pilot scenes", loc="left")
    edges.set_ylabel("Effective attention edge instances (millions)")
    edges.set_xticks(range(len(samples)), [item["scene_id"].split("_")[1] for item in samples])
    edges.set_xlabel("Author scene ID")
    edges.grid(axis="y", alpha=0.2)
    timeline.set_title("Scene encoding and rollout", loc="left")
    timeline.set_ylabel("Edge instances by tick (thousands)")
    timeline.set_xticks([-1, 10, 20, 30, 40, 50, 60, 70], ["init", "10", "20", "30", "40", "50", "60", "70"])
    timeline.set_xlabel("Logical tick")
    timeline.legend(frameon=False, fontsize=8)
    fig.suptitle("ProSim sparse attention in a fixed operator template", x=0.03, ha="left", weight="bold")
    finish(fig, "Fig1_L3_natural_sparse_edges")
    write_csv(OUT / "Fig1_L3_scene_input.csv", samples)
    write_csv(OUT / "Fig1_L3_timeline_input.csv", graph)

    fig, ax = plt.subplots(figsize=(8.3, 4.3))
    for field, label, style in (("preprocess_ms", "CPU preprocessing", "#B75D43"),
                                ("forward_ms", "Model forward", "#1D6974"),
                                ("service_ms", "Service through model completion", "#596979")):
        ax.scatter([int(row["effective_sparse_edge_instances"]) / 1e6 for row in samples],
                   [float(row[field]) for row in samples], label=label, color=style, s=39)
    ax.set_xscale("log")
    ax.set_xlabel("Effective attention edge instances (millions, log scale)")
    ax.set_ylabel("Median per-scene time (ms)")
    ax.set_title("ProSim pilot stage times on H100", loc="left", weight="bold")
    ax.grid(axis="y", alpha=0.2)
    ax.legend(frameon=False, fontsize=8)
    finish(fig, "Fig2_L3_pilot_stage_time")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", required=True)
    args = parser.parse_args()
    summary_dir = ANALYSIS / args.analysis
    summary = json.loads((summary_dir / "summary.json").read_text())
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True})
    OUT.mkdir(exist_ok=True)
    natural(args.analysis, summary_dir)
    effects(args.analysis, summary)
    if summary["formal"]:
        quality(summary)
        hbm(summary_dir)
        action_demand(summary_dir)
        resource_sensitivity(summary_dir)
        prosim()


if __name__ == "__main__":
    main()
