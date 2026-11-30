"""Shared legality and GEMM tiling for reference and event evaluation."""

from dataclasses import dataclass
from hashlib import sha256
from json import dumps
from math import prod


@dataclass(frozen=True)
class Gemm:
    batch: int
    m: int
    n: int
    k: int
    bias: bool

    @property
    def macs(self):
        return self.batch * self.m * self.n * self.k


def digest(value):
    return sha256(dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def classify(hardware, policy):
    """Return invalid for a broken structure, unsupported for an unimplemented policy."""
    positive = (
        "cpu_cores", "cpu_hz", "cpu_chiplets", "npu_chiplets", "npu_tiles_per_chiplet",
        "npu_array_rows", "npu_array_cols", "npu_hz", "npu_sram_bytes_per_tile",
        "d2d_links", "d2d_hz", "d2d_bytes_per_cycle", "d2d_alignment_bytes", "d2d_header_bytes",
        "dma_engines", "dma_hz", "dma_bytes_per_cycle", "dram_controllers", "dram_hz",
        "dram_bytes_per_cycle", "dram_capacity_bytes",
        "cpu_dispatch_cycles", "cpu_view_cycles", "cpu_setup_cycles", "npu_config_cycles",
        "dma_setup_cycles", "d2d_setup_cycles", "dram_setup_cycles",
    )
    if any(type(hardware.get(k)) is not int or hardware[k] <= 0 for k in positive):
        return "invalid", "missing or nonpositive structural parameter"
    if not 0 < policy["cpu_threads"] <= hardware["cpu_cores"]:
        return "invalid", "software CPU threads exceed cores"
    fixed = {"cpu_chiplets": 1, "cpu_isa": "x86_64", "cpu_cores": 1, "npu_chiplets": 1,
             "npu_dtype": "float32", "accumulator_dtype": "float32",
             "d2d_links": 1, "dma_engines": 1, "dram_controllers": 1}
    if any(hardware.get(key) != value for key, value in fixed.items()):
        return "unsupported", "topology, ISA or arithmetic outside implemented model"
    if (policy["id"] != "fixed-placement-output-stationary-v1" or policy["double_buffering"]
            or policy["extra_recomputation"] or policy["cross_operator_npu_residency"]):
        return "unsupported", "software template outside implemented model"
    if (policy["m_block_candidates"] != [128, 64, 32, 16, 8, 4, 2, 1]
            or policy["n_block_max"] != 128):
        return "unsupported", "tiling template outside implemented model"
    return "valid", "declared event-model topology"


def gemm(name, operands, scalars):
    """Recognize the exact FP32 ATen GEMM forms implemented by the target template."""
    if name not in {"aten.addmm.default", "aten.mm.default", "aten.bmm.default"}:
        return None
    bias = name == "aten.addmm.default"
    if len(operands) != (3 if bias else 2) or any(dtype != "float32" for _, dtype in operands):
        return None
    left, right = (shape for shape, _ in operands[-2:])
    if any(dim == 0 for dim in (*left, *right)):
        return None
    if name == "aten.bmm.default":
        if len(left) == len(right) == 3 and left[0] == right[0] and left[2] == right[1]:
            return Gemm(left[0], left[1], right[2], left[2], False)
        return None
    if len(left) != 2 or len(right) != 2 or left[1] != right[0]:
        return None
    if bias and (list(operands[0][0]) != [right[1]] or
                 scalars.get("alpha", 1) != 1 or scalars.get("beta", 1) != 1):
        return None
    return Gemm(1, left[0], right[1], left[1], bias)


def block_bytes(m, n, k, bias):
    """Activation, weight, bias and a single FP32 accumulator/output allocation."""
    return 4 * m * k, 4 * k * n, 4 * n if bias else 0, 4 * m * n


def blocks(spec, hardware, policy):
    """Choose the largest feasible M tile, accounting for the worst N slice."""
    n_block = min(policy["n_block_max"], spec.n)
    capacity = hardware["npu_sram_bytes_per_tile"]
    candidates = (min(m, spec.m) for m in policy["m_block_candidates"])
    for m_block in candidates:
        if sum(block_bytes(m_block, n_block, spec.k, spec.bias)) <= capacity:
            break
    else:
        raise ValueError("no legal GEMM block at fixed N and full K")
    for batch in range(spec.batch):
        for m0 in range(0, spec.m, m_block):
            for n0 in range(0, spec.n, n_block):
                yield batch, m0, min(m0 + m_block, spec.m), n0, min(n0 + n_block, spec.n)

def arithmetic_layout(spec, hardware, policy):
    """Group identical FP32 arithmetic subtiles inside a profile's SRAM macroblocks."""
    arithmetic = policy["functional_arithmetic"]
    if arithmetic["id"] != "profile-A-row-partition-full-K-fp32":
        raise ValueError("unsupported functional arithmetic")
    canonical = dict(hardware, npu_sram_bytes_per_tile=arithmetic["canonical_sram_bytes_per_tile"])
    _, _, canonical_rows, _, _ = next(blocks(spec, canonical, policy))
    macroblocks = list(blocks(spec, hardware, policy))
    subtiles = []
    for batch, m0, m1, n0, n1 in macroblocks:
        if m0 % canonical_rows or (m1 != spec.m and m1 % canonical_rows):
            raise ValueError("physical block splits an arithmetic subtile")
        for start in range(m0, m1, canonical_rows):
            subtiles.append((batch, start, min(start + canonical_rows, m1), n0, n1))
    return len(macroblocks), subtiles
