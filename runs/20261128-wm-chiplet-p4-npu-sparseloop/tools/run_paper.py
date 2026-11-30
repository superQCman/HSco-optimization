"""Execute frozen, read-only author inputs in separate local case directories."""
import argparse
import os
import subprocess
from collections import Counter

import yaml

from common import *

def command(case, out, mapper, optimized=False):
    files = [ROOT / f for f in case["inputs"]]
    libraries = [TL_HOME / "build", SYSROOT / "lib"]
    params = case["params"]
    model = TL_HOME / "build/timeloop-model"
    if mapper:
        model = RUN / "runtime/work/timeloop-mapper-build/build/timeloop-mapper"
        libraries.insert(0, model.parent)
    elif optimized:
        model = RUN / "runtime/work/timeloop-opt-build/build/timeloop-model"
        libraries.insert(0, model.parent)
    elif "author_map" in params:
        files.append(ROOT / params["author_map"])
    if "masks" in params:
        local = yaml.safe_load(files[0].read_text())
        for tensor, path in params["masks"].items():
            local["problem"]["instance"]["densities"][tensor]["data_file_path"] = str(ROOT / path)
        files[0] = out / "workload_resolved.yaml"
        files[0].write_text(yaml.safe_dump(local, sort_keys=False))
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = os.pathsep.join(map(str, libraries))
    return [str(model), *map(str, files)], env

def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("mode", choices=["fixed", "fixed_other_groups", "exact_masks_optimized", "exact_masks_priority", "formats_mapper", "formats_fixed"])
    args = cli.parse_args()
    budget = read(RUN / "configs/PAPER_BUDGET_LOCK.json")["paper_sweep"]
    manifest = read(RUN / "configs/PAPER_CASES.json")
    for file, expected in manifest["pins"].items():
        if sha(ROOT / file) != expected:
            raise ValueError(f"frozen public input changed: {file}")
    mapper = args.mode == "formats_mapper"
    is_format_queue = args.mode.startswith("formats_")
    cases = [c for c in manifest["cases"] if (c["group"] == "fig1") == is_format_queue]
    max_calls = budget["maximum_mapper_calls" if mapper else "maximum_model_calls"]
    modes = [RAW / f"paper_{name}" for name in ("fixed", "exact_masks_optimized", "formats_fixed", "formats_mapper")
             if (name == "formats_mapper") == mapper]
    starts = sum(len(list(dir.glob("*/execution.json"))) for dir in modes)
    other_groups = args.mode == "fixed_other_groups"
    selected = [(i, case) for i, case in enumerate(cases) if not other_groups or case["group"] != "fig12"]
    priority = args.mode == "exact_masks_priority"
    optimized = priority or args.mode == "exact_masks_optimized"
    if optimized:
        cap = read(RUN / "configs/EXACT_MASK_BUDGET_LOCK.json")["new_author_case_launches_max"]
        selected = [(i, case) for i, case in selected if case["group"] == "fig12"
                    and case["params"]["design_set"] == "uniform_actual"
                    and not list((RAW/"paper_fixed").glob(f"{i:03d}_*/status.json"))]
        selected.reverse()
        if priority:
            selected = [(i,case) for i,case in selected if case["label"] == "uniform_actual/L07/actual_data"]
        prior_opt = len(list((RAW/"paper_exact_masks_optimized").glob("*/execution.json")))
        if priority:
            assert prior_opt + len(selected) <= cap
        assert len(selected) <= cap
    assert starts + len(selected) <= max_calls, (starts, len(selected), max_calls)
    # A slow exact-mask run can continue while disjoint evaluations claim case directories.
    output_mode = "fixed" if other_groups else "exact_masks_optimized" if priority else args.mode
    results = RAW / f"paper_{output_mode}"
    results.mkdir(exist_ok=other_groups or priority)
    tally = Counter()
    for i, case in selected:
        case_label = f"{i:03d}_{case['group']}_{case['label'].replace('/', '__')}"
        out = results / case_label
        try:
            out.mkdir()
        except FileExistsError:
            if other_groups or priority:
                continue
            raise
        argv, env = command(case, out, mapper, optimized=optimized)
        write(out / "execution.json", {"case": case, "program_sha256": sha(argv[0]),
                                     "cwd": str(out), "argv": argv, "ld_library_path": env["LD_LIBRARY_PATH"]})
        with (out / "tool.log").open("wb") as stream:
            status = subprocess.run(argv, env=env, cwd=out, stdout=stream, stderr=subprocess.STDOUT, check=False)
        prefix = Path(argv[0]).name
        log = out / f"{prefix}.stats.txt"
        info = {"case": case, "status": status.returncode, "has_stats": log.is_file()}
        print(case_label, status.returncode, info["has_stats"], flush=True)
        write(out / "status.json", info)
        tally["complete" if status.returncode == 0 and log.is_file() else "failed"] += 1
    print(dict(tally), flush=True)

if __name__ == "__main__":
    main()

