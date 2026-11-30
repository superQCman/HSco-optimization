"""Score released artefact results and the external comparisons they expose."""
import argparse
import re
import statistics
from collections import Counter, defaultdict
from decimal import Decimal
from xml.etree import ElementTree as ET

import yaml

from common import *

COUNTERS = re.compile(r"^\s*(Cycles|Computes|Algorithmic Computes|Actual Computes|Skipped Computes|Gated Computes)\s*[:=]\s*(\S+)", re.M)
ENERGY = re.compile(r"^Energy:\s*(\S+)\s*([fpunm]?J)", re.M)
UNITS = {"fJ": 0.001, "pJ": 1, "nJ": 1e3, "uJ": 1e6, "mJ": 1e9, "J": 1e12}
OUTPUT = RUN / "derived"

def numeric_fields(path):
    raw = path.read_text().split("Summary Stats", 1)[1]
    stats = {k: int(Decimal(v)) for k, v in COUNTERS.findall(raw)}
    m = ENERGY.search(raw)
    if m:
        stats["energy_pJ_text"] = float(m[1]) * UNITS[m[2]]
    assert stats["Cycles"] > 0 and any("Computes" in k for k in stats), path
    return stats

def xml_dram(path):
    root = ET.parse(path).getroot()
    for level in root.findall("./engine/topology_/levels_/item/px"):
        name = level.findtext("./specs_/level_specs/level_name")
        if name != "DRAM":
            # Boost's hierarchy calls the generic base LevelSpecs in some releases.
            possible = level.findall("./specs_//level_name")
            if not any(n.text == "DRAM" for n in possible):
                continue
        return [sum(col) for col in zip(*[
            [int(n.text) for n in level.findall(f"./stats_/{tag}/PerDataSpace/item")]
            for tag in ("random_reads", "random_updates", "random_fills")
        ])]
    raise ValueError(f"DRAM XML not found: {path}")

def summarize():
    runs = []
    for mode, prefix in (("fixed", "timeloop-model"), ("exact_masks_optimized", "timeloop-model"),
                         ("formats_mapper", "timeloop-mapper"), ("formats_fixed", "timeloop-model")):
        for result in sorted((RAW / f"paper_{mode}").glob("*/status.json")):
            status = read(result)
            c = status["case"]
            p = result.with_name(f"{prefix}.stats.txt")
            xml = result.with_name(f"{prefix}.map+stats.xml")
            item = {
                "group": c["group"], "label": c["label"], "method": mode, "tool_exit": status["status"],
                "status": "failed_execution", "cycles": None, "ref_cycles": None,
                "actual_computes": None, "ref_actual_computes": None, "energy_pJ_text": None,
                "ref_energy_pJ_text": None, "count_fields_equal": None, "stats": relative(p) if p.exists() else None,
                "reference": c["reference"],
            }
            if status["status"] or not status["has_stats"]:
                runs.append((item, c["params"], xml))
                continue
            actual = numeric_fields(p)
            item["cycles"] = actual["Cycles"]
            item["actual_computes"] = actual.get("Actual Computes", actual.get("Computes"))
            item["energy_pJ_text"] = actual.get("energy_pJ_text")
            item["status"] = "computed"
            if c["reference"]:
                expected = numeric_fields(ROOT / c["reference"])
                item["ref_cycles"] = expected["Cycles"]
                item["ref_actual_computes"] = expected.get("Actual Computes", expected.get("Computes"))
                item["ref_energy_pJ_text"] = expected.get("energy_pJ_text")
                counts = set(actual) & set(expected) - {"energy_pJ_text"}
                item["count_fields_equal"] = all(actual[k] == expected[k] for k in counts)
                item["status"] = "matched_release" if item["count_fields_equal"] else "different_release_counters"
                if c["group"] == "table7":
                    ref_xml = (ROOT / c["reference"]).with_name("timeloop-model.map+stats.xml")
                    item["count_fields_equal"] &= xml_dram(xml) == xml_dram(ref_xml)
                    item["status"] = "matched_release" if item["count_fields_equal"] else "different_release_counters"
            runs.append((item, c["params"], xml))
    return runs

def dstc(rows):
    baseline = yaml.safe_load((SETUPS / "fig13_dstc_setup/scripts/baseline.yaml").read_text())
    dense = next(row["cycles"] for row, p, _ in rows if p["A_density"] == p["B_density"] == 1)
    data = []
    for row, p, _ in rows:
        a, b = p["A_density"], p["B_density"]
        if row["cycles"] is None:
            continue
        pred = row["cycles"]/dense
        ref = baseline[a][b]/baseline[1.][1.]
        plot = a != 1.0 and ref != 1.0
        data.append({**p, "cycles": row["cycles"], "normalized_to_dense": pred,
                     "paper_reference": ref, "paper_plot": plot,
                     "ape_pct": abs(pred-ref)/ref*100,
                     "paper_script_rounded_ape_pct": abs(round(pred,2)-round(ref,2))/round(ref,2)*100 if plot else None})
    write_csv(OUTPUT / "FIG13_DSTC.csv", data)
    return {"paper_plot_points": sum(x["paper_plot"] for x in data),
            "paper_script_mape_pct": statistics.mean(x["paper_script_rounded_ape_pct"] for x in data if x["paper_plot"]),
            "unrounded_ape_all_nondense_pct": statistics.mean(x["ape_pct"] for x in data if x["paper_reference"] != 1)}

def eyeriss_v2(rows):
    baseline = yaml.safe_load((SETUPS / "fig12_eyerissv2_pe_setup/scripts/ground_truth_cycles.yaml").read_text())
    data = []
    for row, p, _ in rows:
        if row["cycles"] is not None:
            ref = baseline[p["layer"]]
            data.append({"design_set":p["design_set"], "layer":p["layer"], "density_scheme":p["density_scheme"],
                         "mask_source_count":len(p.get("masks",{})), "cycles": row["cycles"], "baseline_cycles": ref,
                         "ape_pct": abs(row["cycles"]-ref)/ref*100})
    write_csv(OUTPUT / "FIG12_EYERISS_V2.csv", data)
    uniform = [x["ape_pct"] for x in data if x["design_set"] == "uniform_only"]
    actual = [x["ape_pct"] for x in data if x["density_scheme"] == "actual_data"]
    return {"uniform_reference_layers": len(uniform), "uniform_mape_pct": statistics.mean(uniform),
            "actual_mask_layers": len(actual), "actual_mask_mape_pct": statistics.mean(actual) if actual else None}

def table7(rows):
    measured = [1.2,1.4,1.7,1.8,1.9]
    expected = [1.2,1.4,1.7,1.9,1.9]
    data = []
    for row, p, xml in rows:
        if row["cycles"] is None:
            continue
        layer = int(p["layer"][-1])-1
        density = yaml.safe_load((SETUPS / "table7_eyeriss_setup/workload" / f"{p['layer']}.yaml").read_text())
        dense_inputs = density["problem"]["instance"]["densities"]["Inputs"] > .9
        weights, inputs, outputs = xml_dram(xml)
        dense_total = sum(xml_dram(ROOT / p["dense_reference_xml"]))
        ratio = dense_total / (weights + inputs/(1.0 if dense_inputs else .76) + outputs/.76)
        data.append({"layer": p["layer"], "cycles": row["cycles"], "reference_cycles": row["ref_cycles"],
                     "compression_ratio": ratio, "rounded": round(ratio,1), "published_sparseloop": expected[layer],
                     "published_hardware": measured[layer]})
    write_csv(OUTPUT / "TABLE7_EYERISS.csv", data)
    return {"ratios_rounded": [x["rounded"] for x in data],
            "match_published": all(x["rounded"] == x["published_sparseloop"] for x in data),
            "mape_vs_published_hardware_pct": statistics.mean(abs(x["rounded"]/x["published_hardware"]-1)*100 for x in data)}

def normalized_stc(rows):
    grouped = defaultdict(list)
    for r, p, _ in rows:
        if r["cycles"] is not None:
            grouped[(p["weight_density"], p["architecture"])].append(r)
    dense = grouped[(1., "TC-RF2x-24-bandwidth")]
    dense_cycles = sum(x["cycles"] for x in dense)
    dense_energy = sum(x["energy_pJ_text"] for x in dense)
    data = []
    for (density, arch), group in sorted(grouped.items()):
        supported = not (arch.startswith("STC-") and density < 0.5)
        data.append({"weight_density": density, "architecture": arch, "layers": len(group), "supported": supported,
                     "norm_cycles": sum(r["cycles"] for r in group)/dense_cycles if supported else None,
                     "norm_energy_from_rounded_text": sum(r["energy_pJ_text"] for r in group)/dense_energy if supported else None})
    write_csv(OUTPUT / "FIG15_STC.csv", data)
    point = next(x for x in data if x["architecture"] == "STC-RF2x-24-bandwidth" and x["weight_density"] == 0.5)
    return {"configurations": len(data), "scope": "Selected authors' ResNet50 layers at weight density 0.5",
            "STC_2_to_4_speedup_vs_dense": 1/point["norm_cycles"], "energy_scope": "supplied 45-nm ERT; text summaries are rounded"}

def format_comparison(rows):
    data = [dict(p, cycles=r["cycles"], energy_pJ=r["energy_pJ_text"], run_method=r["method"])
            for r,p,_ in rows if r["cycles"] is not None]
    write_csv(OUTPUT / "FIG1_FORMATS.csv", data)
    by_d = defaultdict(dict)
    for point in data:
        by_d[point["density"]][point["representation"]] = point
    return {"density_points": len(by_d),
            "fewer_cycles": {str(d): sorted(k for k in v if v[k]["cycles"]==min(x["cycles"] for x in v.values())) for d,v in sorted(by_d.items())},
            "less_energy": {str(d): sorted(k for k in v if v[k]["energy_pJ"]==min(x["energy_pJ"] for x in v.values())) for d,v in sorted(by_d.items())}}

def run():
    global OUTPUT
    cli = argparse.ArgumentParser()
    cli.add_argument("--paper-core", action="store_true")
    args = cli.parse_args()
    if args.paper_core:
        OUTPUT = OUTPUT / "paper_core"
        OUTPUT.mkdir()
    raw_runs = summarize()
    unique = {}
    for entry in raw_runs:
        r, _, _ = entry
        key = (r["group"],r["label"])
        prior = unique.get(key)
        if prior is None or prior[0]["cycles"] is None:
            unique[key] = entry
        elif r["cycles"] is not None:
            assert r["cycles"]==prior[0]["cycles"] and r["actual_computes"]==prior[0]["actual_computes"],key
    entries = list(unique.values())
    write_csv(OUTPUT / "PAPER_RESULTS.csv", [r for r,_,_ in entries])
    group_files = {"fig1": format_comparison, "fig12": eyeriss_v2, "table7": table7, "fig13": dstc, "fig15": normalized_stc}
    summary = {}
    for name, summarize_group in group_files.items():
        group = [x for x in entries if x[0]["group"] == name]
        if not any(row["cycles"] for row,_,_ in group):
            summary[name] = {"status": "no_result"}
            continue
        summary[name] = {"case_statuses": dict(Counter(x[0]["status"] for x in group)),
                         "paper_metric": summarize_group(group)}
    summary["scope"] = "Public MICRO22 artifact points, released fixed mappings (except Fig.1 mapper), externally reported baselines where provided. SCNN Fig.11 simulator/reference not released here. No generalization to chiplet FP32 timing."
    actual = Counter(item["group"] for item,_,_ in entries if item["cycles"] is not None)
    assert all(actual[group]>=n for group,n in {"fig1":16,"fig12":8,"table7":5,"fig13":10,"fig15":96}.items()),actual
    summary["successful_cases"] = dict(actual)
    summary["executions_with_status_records"] = len(raw_runs)
    summary["fig12_remaining_release_points"] = 14 - actual["fig12"]
    write(OUTPUT / "PAPER_SCORES.json", summary)
    print(summary)

if __name__ == "__main__":
    run()

