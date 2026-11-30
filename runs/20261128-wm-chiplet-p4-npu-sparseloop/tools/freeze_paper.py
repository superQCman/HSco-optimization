"""Freeze pristine author's model inputs and reference files for all five evaluations."""
import datetime
import platform
import os
import subprocess
import sys
from collections import Counter

import yaml

from common import *

def case(group, label, inputs, reference=None, params=None):
    return {"group": group, "label": label, "inputs": [relative(p) for p in inputs],
            "reference": relative(reference) if reference else None, "params": params or {}}

def matches(group_path, name):
    return sorted((group_path / name).glob("*.yaml"))

def figure1():
    home = SETUPS / "fig1_format_comparison_setup"
    for ref in sorted((home / "ref_outputs").glob("output_*")):
        _, density, data_format = ref.name.split("_", 2)
        inputs = (matches(home, "arch") + matches(home, "dataflow")
                  + [home / "sparse-opt" / f"{data_format}.yaml"]
                  + matches(home, "mapper")
                  + [home / "workload" / f"spmspm.prob.{density}.yaml"]
                  + matches(home, "ert_art"))
        params = {"density": float(density), "representation": data_format,
                  "author_map": relative(ref / "timeloop-mapper.map.yaml")}
        yield case("fig1", ref.name, inputs, ref / "timeloop-mapper.stats.txt", params)

def figure12():
    home = SETUPS / "fig12_eyerissv2_pe_setup"
    for group, design in (("uniform_only", "mobilenet0.5-sparse.yaml"),
                          ("uniform_actual", "mobilenet0.5-sparse_with_actual.yaml")):
        for point in yaml.safe_load((home / "design-points" / design).read_text()):
            wl, layer, config, density = [point[k] for k in ("workloadID", "layerID", "configID", "densityID")]
            ref = home / "ref_outputs" / group / layer / density / "output/timeloop-model.stats.txt"
            if not ref.is_file():
                continue
            workload = home / "workload" / wl / density
            params = {"layer": layer, "density_scheme": density, "design_set": group}
            if density == "actual_data":
                params["masks"] = {
                    kind: relative(workload / "actual_data_masks" / f"{layer}_{suffix}.txt")
                    for kind, suffix in (("Inputs", "iacts"), ("Weights", "weights"))
                }
            inputs = [workload / f"{layer}.yaml", home / "hardware-specs/designs/arch.yaml",
                      home / "hardware-specs/configurations" / f"{config}.yaml",
                      home / "ert_art/ERT.yaml", home / "ert_art/ART.yaml",
                      home / "mappings" / wl / f"{layer}-perfect_factor.yaml"]
            yield case("fig12", f"{group}/{layer}/{density}", inputs, ref, params)

def table7():
    groups = SETUPS / "table7_eyeriss_setup"
    for item in sorted((groups / "ref_outputs").glob("alexnet_conv*")):
        yield case("table7", item.name, [item / n for n in ("aggregated_input.yaml", "ERT.yaml", "ART.yaml")],
                   item / "output/timeloop-model.stats.txt",
                   {"layer": item.name, "dense_reference_xml": relative(groups / "dense_outputs" / item.name / "output/timeloop-model.map+stats.xml")})

def figure13():
    home = SETUPS / "fig13_dstc_setup"
    for item in sorted((home / "ref_outputs").glob("B_*-A_*")):
        b, a = item.name.split("-")
        yield case("fig13", item.name, [item / n for n in ("aggregated_input.yaml", "ERT.yaml", "ART.yaml")],
                   params={"A_density": float(a[2:]), "B_density": float(b[2:])})

def figure15():
    home = SETUPS / "fig15_stc_related_setup/ref_outputs/resnet50_selected"
    for ref in sorted(home.rglob("timeloop-model.stats.txt")):
        item = ref.parent.parent
        density, workload, arch = item.relative_to(home).parts
        yield case("fig15", "/".join([density, workload, arch]),
                   [item / n for n in ("aggregated_input.yaml", "ERT.yaml", "ART.yaml", "map.yaml")],
                   ref, {"weight_density": float(density[3:]), "shape_density_key": workload, "architecture": arch})

def git(args, multiline=False):
    result = subprocess.run(["git", "-C", str(ROOT), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        return {"exit": result.returncode, "diagnostic": result.stderr.splitlines()[0]}
    if multiline:
        (RUN / "environment/dirty.patch").write_text(result.stdout)
        return {"exit": 0, "patch": "environment/dirty.patch"}
    return {"exit": 0, "value": result.stdout.strip()}

def main():
    cases = [*figure1(), *figure12(), *table7(), *figure13(), *figure15()]
    counts = Counter(d["group"] for d in cases)
    assert counts == {"fig1": 16, "fig12": 14, "table7": 5, "fig13": 10, "fig15": 96}, counts
    pins = set()
    for d in cases:
        pins.update(d["inputs"])
        if d["reference"]:
            pins.add(d["reference"])
        params = d["params"]
        for key in ("author_map", "dense_reference_xml"):
            if key in params:
                pins.add(params[key])
        pins.update(params.get("masks", {}).values())
    pins.update(relative(p) for p in [
        BASE / "configs/REAL_FRAGMENTS.json", TL_HOME / "LICENSE", TL_HOME / "build/timeloop-model",
        TL_HOME / "build/libtimeloop-model.so", SETUPS / "fig13_dstc_setup/scripts/baseline.yaml",
        SETUPS / "fig12_eyerissv2_pe_setup/results-summary/num_cycles.csv",
        ARTIFACT / "notebook/artifact_evaluations.ipynb", RUN / "configs/PAPER_BUDGET_LOCK.json",
        P3 / "configs/request_A.json", P3 / "configs/request_B.json",
    ])
    pins = {p: sha(ROOT / p) for p in sorted(pins)}
    write(RUN / "configs/PAPER_CASES.json", {"cases": cases, "pins": pins})
    write(RUN / "manifest.start.json", {
        "run_id": RUN.name, "time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "scope": "Official Sparseloop reproduction followed by NPU replay validation in separate frozen queues",
        "source_files_locked": len(pins), "cases_locked": dict(counts), "since_policy": "No job wall-time limit.",
        "config_sha256": sha(RUN / "configs/PAPER_CASES.json"),
        "paper_sources": ["https://sparseloop.mit.edu/", "https://arxiv.org/abs/2205.05826",
                          f"https://github.com/Accelergy-Project/micro22-sparseloop-artifact/tree/{PAPER}"],
    })
    write(RUN / "environment/runtime.json", {
        "python": sys.version, "yaml": yaml.__version__, "host": platform.uname()._asdict(),
        "affinity": sorted(os.sched_getaffinity(0)),
        "git_commit": git(["rev-parse", "--verify", "HEAD"]),
        "dirty_patch": git(["diff", "--binary", "HEAD"], multiline=True),
    })
    print(dict(counts), "pinned inputs", len(pins))

if __name__ == "__main__":
    main()

