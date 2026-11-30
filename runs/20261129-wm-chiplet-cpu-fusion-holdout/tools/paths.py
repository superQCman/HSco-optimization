import csv
import gzip
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

RUN = Path(__file__).resolve().parents[1]
ROOT = RUN.parents[1]
RUNS = ROOT / "runs"
SHARED = RUNS / "20261129-wm-chiplet-shared-path-validation"
JOINT = RUNS / "20261129-wm-chiplet-joint-calibration"
TRI = RUNS / "20261128-wm-chiplet-p4-tdmpc2-cpu-triangulation"
P3 = RUNS / "20261127-wm-chiplet-p3-replay"
CON = RUNS / "20261128-wm-chiplet-p4-concorde-continuous-supply"
GEM = RUNS / "20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2/build/X86/gem5.fast"
RAW = RUN / "raw/P4"
OUT = RUN / "derived"
CONF = RUN / "configs"
WORK = RUN / "runtime/work"

def read(p):
    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", encoding="utf-8") as stream:
        return json.load(stream)

def save(p, obj):
    with p.open("x", encoding="utf8") as stream:
        json.dump(obj, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")

def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for buf in iter(lambda: f.read(1 << 20), b""):
            h.update(buf)
    return h.hexdigest()

def pins(items):
    return {str(p.relative_to(ROOT)):sha(p) for p in items}

def verify(items):
    for name, digest in items.items():
        assert sha(ROOT/name) == digest, name

def call(argv, **kwargs):
    args = [str(w) for w in argv]
    print("exec", json.dumps(args), flush=True)
    return subprocess.run(args, check=True, **kwargs)

def ledger():
    return [json.loads(s) for s in (RUN/"commands.log").read_text().splitlines()]

LOCK = read(CONF/"ROUND_LOCK.json")
CASES = {s["id"]:s for s in LOCK["cases"]}
