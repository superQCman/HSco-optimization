#!/usr/bin/env python3
"""Measure CPU wall throughput and GPU services in the resource treatment container."""

import hashlib
import json
import time

import torch

from l1_intervention_entry import cpu_state


def cpu_service():
    rounds = 1_500_000
    before = cpu_state()
    samples = []
    for _ in range(3):
        start_cpu = time.thread_time_ns()
        start_wall = time.perf_counter_ns()
        result = hashlib.pbkdf2_hmac("sha256", b"phase0-fixed", b"calibration", rounds)
        samples.append({"work_iterations": rounds, "wall_ns": time.perf_counter_ns() - start_wall,
                        "thread_cpu_ns": time.thread_time_ns() - start_cpu, "result": result.hex()})
    return {"before": before, "after": cpu_state(), "samples": samples}


def gpu_service(operation, work, unit):
    for _ in range(10):
        operation()
    torch.cuda.synchronize()
    samples = []
    for _ in range(3):
        start = torch.cuda.Event(enable_timing=True)
        end = torch.cuda.Event(enable_timing=True)
        start.record()
        for _ in range(40):
            operation()
        end.record()
        end.synchronize()
        samples.append(end.elapsed_time(start) / 40)
    return {"work_per_iteration": work, "work_unit": unit, "cuda_event_ms": samples}


def main():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    cpu = cpu_service()
    if torch.cuda.device_count() != 1 or "H100" not in torch.cuda.get_device_name(0):
        raise RuntimeError("Expected the same single H100 for each measurement")
    dim = 4096
    a = torch.ones((dim, dim), dtype=torch.bfloat16, device="cuda")
    b = torch.ones_like(a)
    c = torch.empty_like(a)
    gemm = gpu_service(lambda: torch.mm(a, b, out=c), 2 * dim ** 3, "FLOPs")
    if c[0, 0].item() != dim:
        raise ValueError("Incorrect GPU GEMM result")
    n = 32 * 1024 * 1024
    x = torch.full((n,), 0.5, dtype=torch.float32, device="cuda")
    y = torch.full_like(x, 0.5)
    z = torch.empty_like(x)
    triad = gpu_service(lambda: torch.add(x, y, alpha=3, out=z), 12 * n, "logical_bytes")
    if z[0].item() != 2.0:
        raise ValueError("Incorrect GPU triad result")
    print(json.dumps({"cpu": cpu, "gemm": gemm, "triad": triad, "device": torch.cuda.get_device_name(0)}, indent=2))


if __name__ == "__main__":
    main()
