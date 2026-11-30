#!/usr/bin/env python3
"""Summarize device calibration separately from model evidence."""

import argparse
import csv
import json
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parents[1]


def read_ncu(path):
    with path.open() as stream:
        data = csv.DictReader(stream)
        units = next(data)
        rows = list(data)
    scope = []
    byte_multiplier = {"byte": 1, "Kbyte": 1000, "Mbyte": 1000000, "Gbyte": 1000000000}
    for row in rows:
        scope.append({"kernel": row["Kernel Name"], **{
            "read_bytes" if "read" in key else "write_bytes": round(
                float(row[key].replace(",", "")) * byte_multiplier[units[key]]
            ) for key in ("dram__bytes_read.sum", "dram__bytes_write.sum")
        }})
    return scope


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("calibration_directory", type=Path)
    args = parser.parse_args()
    source = args.calibration_directory.resolve()
    output = {}
    for mode in ("gemm", "triad"):
        attempts = [json.loads(p.read_text()) for p in sorted(source.glob(f"timing-{mode}-*.json"))]
        if len(attempts) != 3 or any(item["output_check"] != "pass" for item in attempts):
            raise ValueError(f"Incomplete {mode} calibration")
        elapsed = median(item["mean_gpu_ms"] for item in attempts)
        metric = "logical_flops_per_iteration" if mode == "gemm" else "logical_bytes_per_iteration"
        counters = source / f"ncu-{mode}.csv"
        output[mode] = {
            "median_gpu_ms": elapsed,
            "service_value": attempts[0][metric] / (elapsed * 1e9),
            "service_unit": "TFLOP/s (BF16 inputs, FP32 accumulation)" if mode == "gemm" else "TB/s (logical triad bytes)",
            "repetitions": [it["mean_gpu_ms"] for it in attempts],
            "physical_hbm_kernel_counters": read_ncu(counters) if counters.is_file() else None,
        }
    result = {"source_directory": str(source.relative_to(ROOT)), "calibration": output,
              "source_kind": "measured_h100_calibration", "workload_qualification_evidence": False}
    (ROOT / "platform/calibration_summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
