#!/usr/bin/env python3
"""Plot measured Walker release, demand, and quota results."""

import csv
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from l1_analyze import ROOT, read_json
from l1_release_supplement import FORMAL, OUT


def main():
    summary = read_json(OUT / "summary.json")
    with (OUT / "quota_windows.csv").open() as stream:
        windows = list(csv.DictReader(stream))
    with (FORMAL / "g2_hbm.csv").open() as stream:
        counters = list(csv.DictReader(stream))
    hbm = {role: median((int(row["hbm_device_read_bytes"]) + int(row["hbm_device_write_bytes"])) / 1e6
                        for row in counters if row["role"] == role)
           for role in ("replan", "reuse")}
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.titleweight": "bold", "axes.labelcolor": "#262c35", "pdf.fonttype": 42})
    fig, panels = plt.subplot_mosaic([["hbm", "release"], ["quota", "episode"], ["trace", "trace"]],
                                     figsize=(11.5, 10.7), layout="constrained")
    tint = "#16736b"
    accent = "#ae541f"
    ax = panels["hbm"]
    bars = ax.bar(("Replan", "Reuse"), tuple(hbm.values()), color=(accent, tint), width=0.58)
    ax.set_yscale("log")
    ax.set_ylim(.55, 1000)
    ax.bar_label(bars, labels=[f"{value:.2f}" for value in hbm.values()], padding=3)
    ax.set_ylabel("Measured HBM read + write (MB)")
    ax.set_title("Matched controller actions", loc="left")
    ax.grid(axis="y", alpha=.2)

    ax = panels["release"]
    schedule = summary["release_schedule"]
    for y, length in enumerate(("50", "100")):
        item = schedule[length]["within_seed"]["controller_ns"]
        value = 100 * item["estimate"]
        lower, upper = (100 * v for v in item["ci95"])
        ax.errorbar(value, y, xerr=[[value - lower], [upper - value]], color=tint, marker="o", capsize=4)
    ax.axvline(0, color="#768393", lw=1)
    ax.set_yticks([0, 1], ["50 steps (5 seeds)", "100 steps (3 seeds)"])
    ax.invert_yaxis()
    ax.set_xlabel("Controller time change in more clustered windows (%)")
    ax.set_title("Equal calls and logged logical work", loc="left")
    ax.grid(axis="x", alpha=.2)

    ax = panels["quota"]
    groups = ("low", "middle", "high")
    seed_list = sorted({int(row["seed"]) for row in windows})
    for row in windows:
        group = groups.index(row["stratum"])
        shift = (seed_list.index(int(row["seed"])) - (len(seed_list) - 1) / 2) * .044
        ax.scatter(group + shift, float(row["slowdown_window_wall_ns"]) * 100, s=18, color="#a4b1bc", alpha=.52)
    for index, group in enumerate(groups):
        estimate = summary["quota_sensitivity"]["by_stratum"][group]["window_wall_ns"]
        value = 100 * estimate["estimate"]
        low, high = (100 * number for number in estimate["ci95"])
        ax.errorbar(index, value, yerr=[[value - low], [high - value]], marker="D", capsize=4, color=tint, zorder=5)
    ax.set_xticks(range(3), ["≤18 replans", "19–20 replans", "≥21 replans"])
    ax.set_ylabel("Full 50-step window slowdown (%)")
    ax.set_title("Same trajectories under CPU quota", loc="left")
    ax.grid(axis="y", alpha=.2)

    ax = panels["episode"]
    delta = summary["quota_sensitivity"]["mean_added_episode_ns"]
    fields = ("extra_controller_ns", "extra_environment_ns", "extra_other_ns")
    positions = ("Controller", "Environment / validation", "Other")
    values = [delta[key] / 1e6 for key in fields]
    bars = ax.barh(positions, values, color=(accent, tint, "#a4b1bc"), height=.56)
    ax.bar_label(bars, labels=[f"{v:.0f}" for v in values], padding=4)
    ax.set_xlim(0, max(values) * 1.18)
    ax.invert_yaxis()
    ax.set_xlabel("Mean added episode time (ms, 6 paired seeds)")
    ax.set_title("Where the added wall time appears", loc="left")
    ax.grid(axis="x", alpha=.2)

    ax = panels["trace"]
    trace = read_json(OUT / "quota_timeline_summary.json")["median_deltas_by_role"]
    metrics = {"Action wall time": "extra_action_wall_ns",
               "GPU inter-kernel gaps": "extra_gpu_between_first_and_last_kernel_gaps_ns",
               "CUDA launch API time": "extra_host_launch_api_wall_ns",
               "GPU kernel busy time": "extra_gpu_kernel_union_ns"}
    locations = list(range(len(metrics)))
    for role, offset, color in (("replan", -.17, accent), ("reuse", .17, tint)):
        values = [trace[role][key] / 1e6 for key in metrics.values()]
        positions = [y + offset for y in locations]
        ax.barh(positions, values, color=color, height=.3, label=role.capitalize())
        for y, value in zip(positions, values):
            label = f"{value:+.2f}" if abs(value) >= .01 else f"{value:+.4f}"
            if abs(value) < .0001:
                label = "≈0"
            ax.annotate(label, (max(0, value), y), xytext=(4, 0), textcoords="offset points", va="center", fontsize=9)
    ax.set_yticks(locations, list(metrics))
    ax.invert_yaxis()
    ax.set_xlim(-.16, 10.4)
    ax.set_xlabel("Median change under CPU quota (ms, two paired seeds, intervals may overlap)")
    ax.set_title("Matched GPU and host activity from two-condition timelines", loc="left")
    ax.grid(axis="x", alpha=.2)
    ax.legend(loc="lower right", frameon=False)

    fig.suptitle("Walker-walk supplementary workload evidence", fontsize=16, fontweight="bold")
    for suffix in ("pdf", "png"):
        fig.savefig(ROOT / f"figures/Fig_L1_release_and_quota.{suffix}", dpi=175)


if __name__ == "__main__":
    main()
