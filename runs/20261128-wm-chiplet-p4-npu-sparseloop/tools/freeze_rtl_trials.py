"""Freeze foreground and held-out service cases before opening their references."""
from itertools import product
from common import *

def ceildiv(a, b):
    return (a + b - 1) // b

def array_legacy(shape):
    m, n, k, bias = shape
    return ceildiv(m, 16) * ceildiv(n, 16) * (k + 30) + bias*ceildiv(m*n, 256)

def array_structural(shape):
    m, n, k, bias = shape
    # One clear, K products, and row/column hops for each active subwave.
    waves = product(range(0, m, 16), range(0, n, 16))
    return sum(1 + k + min(m-i, 16) - 1 + min(n-j, 16) - 1 for i,j in waves) + bias*ceildiv(m*n, 16)

def new_row(key, shape, stall=0):
    return {"id": key, "shape": list(shape), "stall_period": stall,
            "legacy_cycles": array_legacy(shape), "structural_nominal_cycles": array_structural(shape)}

def dma_row(key, kind, length, stall=0, real=False):
    return {"id": key, "kind": kind, "bytes": length, "stall_period": stall,
            "real_data": real, "legacy_cycles": 6 + ceildiv(length, 32)}

def main():
    cases = read(RUN / "derived/REAL_SERVICE_INVENTORY.json")
    baseline = read(BASE / "configs/REAL_FRAGMENTS.json")["npu"]
    expect_shape = (*baseline["mnk"], 1)
    assert expect_shape == (1,128,24,1)
    shapes = sorted({tuple(item["mnkb"]) for p in cases.values() for item in p["compute_cases"]})
    sizes = sorted({(item["kind"], item["bytes"]) for p in cases.values() for item in p["dma_cases"]})
    caps = read(RUN / "configs/FRAGMENT_BUDGET_LOCK.json")["references"]
    assert len(shapes) <= caps["num_eligible_compute_service_keys_max"]
    assert len(sizes) <= caps["num_eligible_dma_service_keys_max"]
    real_dma = sorted((item["kind"], item["payload_bytes"])
                      for item in baseline["events_from_p3"] if item["kind"] in {"dma_read", "dma_write"})
    assert real_dma == [("dma_read",12896),("dma_write",512)]
    array = {
        "real": [new_row(85, expect_shape)],
        "control": [new_row(185, expect_shape, 8)],
        "holdout": [new_row(300+i, s) for i,s in enumerate(shapes) if s != expect_shape],
    }
    dma = {
        "real_read": [dma_row(84, "dma_read", 12896, real=True)],
        "real_write": [dma_row(86, "dma_write", 512, real=True)],
        "development": [
            dma_row(i+110, kind, b)
            for i,(kind,b) in enumerate(product(("dma_read", "dma_write"), (32,4096,4100,8192)))
        ],
        "control": [dma_row(184, "dma_read", 12896, stall=8)],
        "holdout": [dma_row(400+i, kind, b) for i,(kind,b) in enumerate(sizes) if (kind,b) not in real_dma],
    }
    pins = [
        RUN / "configs/FRAGMENT_BUDGET_LOCK.json", RUN / "derived/REAL_SERVICE_INVENTORY.json",
        RUN / "sources/BACKENDS.json", RUN / "tools/freeze_rtl_trials.py",
        BASE / "configs/REAL_FRAGMENTS.json",
        P3 / "configs/effective_A.json", P3 / "configs/effective_B.json",
        P3 / "raw/P2/td_capture/qualification.json", *sorted((RUN / "rtl").glob("*.sv")),
    ]
    write(RUN / "configs/RTL_TRIALS.json",
          {"array": array, "dma": dma, "pins": {relative(path): sha(path) for path in pins},
           "policy": "Array nominal predictions fixed before RTL. Held-out DMA labels frozen now; DMA cost parameters and predictions freeze after development and before held-out RTL."})
    print("real shapes", len(shapes), "real DMA types and lengths", len(sizes))

if __name__ == "__main__":
    main()

