"""Strictly bounded paths and immutable evidence for shared-path validation."""
import csv
import gzip
import hashlib
import json
from pathlib import Path

RUN = Path(__file__).resolve().parents[1]
ROOT = RUN.parents[1]
RUNS = ROOT / "runs"
P3 = RUNS / "20261127-wm-chiplet-p3-replay"
JOINT = RUNS / "20261129-wm-chiplet-joint-calibration"
CPU = RUNS / "20261128-wm-chiplet-p4-tdmpc2-cpu-triangulation"
CONCORDE = RUNS / "20261128-wm-chiplet-p4-concorde-continuous-supply"
NPU = RUNS / "20261128-wm-chiplet-p4-npu-sparseloop"
G5SRC = RUNS / "20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2"
GEM5 = G5SRC / "build/X86/gem5.fast"
CONF = RUN / "configs"
OUT = RUN / "derived"
WORK = RUN / "runtime/work"
RAW = RUN / "raw"
H100 = ROOT / "wm_h100_phase0"
LOGIC = P3 / "workloads/tdmpc2_adarep/logical_ir.json"
LOCK = CONF / "ROUND_LOCK.json"

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda: f.read(1024*1024), b""):
            h.update(data)
    return h.hexdigest()

def read(path):
    source = gzip.open if path.suffix==".gz" else open
    with source(path, "rt", encoding="utf8") as f:
        return json.load(f)

def write(path,value):
    source = gzip.open if path.suffix==".gz" else open
    with source(path, "xt", encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")

def write_rows(path,rows):
    assert rows
    with path.open("x",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def rel(path):
    return str(path.relative_to(ROOT))

def pins(paths):
    return {rel(p):sha(p) for p in paths}

def verify(hashes):
    for name,value in hashes.items():
        assert sha(ROOT/name)==value,name

def history():
    path=RUN/"commands.log"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

def started(prefix):
    return [e for e in history() if e["event"]=="start" and e["id"].startswith(prefix)]

def assert_budget(prefix,cap):
    assert len(started(prefix))<=cap,(prefix,cap)
