"""Paths, checksums and data writing for this scoped NPU evidence run."""
import csv
import hashlib
import json
from pathlib import Path

RUN = Path(__file__).resolve().parents[1]
ROOT = RUN.parents[1]
BASE = ROOT / "runs/20261127-wm-chiplet-p4-baselines"
P3 = ROOT / "runs/20261127-wm-chiplet-p3-replay"
OLD_P4 = ROOT / "runs/20261127-wm-chiplet-p4"
RAW = RUN / "raw/P4"
PAPER = "de0374aa00fdf23c1fe5b0715ceb1cbada6d9661"
TIMELOOP = "1eb0fd0a62fea1f3df4580a1b6c7ae6238772fbb"
ARTIFACT = BASE / f"sources/micro22-sparseloop-artifact-{PAPER}/workspace/2022.micro.artifact"
SETUPS = ARTIFACT / "evaluation_setups"
TL_HOME = BASE / f"sources/timeloop-{TIMELOOP}"
SYSROOT = BASE / "sources/focal-sysroot"

def sha(path):
    with Path(path).open("rb") as stream:
        value = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024**2), b""):
            value.update(chunk)
    return value.hexdigest()

def relative(path):
    return Path(path).relative_to(ROOT).as_posix()

def read(path):
    return json.loads(Path(path).read_bytes())

def write(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")

def write_csv(path, rows):
    with Path(path).open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

