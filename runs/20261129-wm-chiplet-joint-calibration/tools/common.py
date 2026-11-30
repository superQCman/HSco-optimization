"""Paths, exact evidence identities and bounded file IO for this joint run."""
import csv
import gzip
import hashlib
import json
from pathlib import Path

RUN=Path(__file__).resolve().parents[1]
ROOT=RUN.parents[1]
RAW=RUN/"raw/P4"
OUT=RUN/"derived"
WORK=RUN/"runtime/work"
CONF=RUN/"configs"
RUNS=ROOT/"runs"
CPU=RUNS/"20261128-wm-chiplet-p4-tdmpc2-cpu-triangulation"
CONCORDE=RUNS/"20261128-wm-chiplet-p4-concorde-continuous-supply"
NPU=RUNS/"20261128-wm-chiplet-p4-npu-sparseloop"
P3=RUNS/"20261127-wm-chiplet-p3-replay"
G5SRC=RUNS/"20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2"
GEM5=G5SRC/"build/X86/gem5.fast"
ELF=CPU/"raw/P4/guests/walker_layernorm"
LOGIC=P3/"workloads/tdmpc2_adarep/logical_ir.json"
RTL=NPU/"sources/vendor"
CLOCK=36000000000

def digest(path):
    code=hashlib.sha256()
    with path.open("rb") as fd:
        for chunk in iter(lambda:fd.read(1024**2),b""):
            code.update(chunk)
    return code.hexdigest()

def relative(path):
    return str(path.relative_to(ROOT))

def read(path):
    op=gzip.open if path.suffix==".gz" else open
    with op(path,"rt",encoding="utf8") as f:
        return json.load(f)

def write(path,value):
    with path.open("x",encoding="utf8") as fd:
        json.dump(value,fd,ensure_ascii=False,indent=2,allow_nan=False)
        fd.write("\n")

def write_csv(path, rows):
    with path.open("x",newline="",encoding="utf8") as f:
        wr=csv.DictWriter(f,fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)

def pins(items):
    return {relative(p):digest(p) for p in items}

def verify_pins(hashes):
    for name,code in hashes.items():
        assert digest(ROOT/name)==code,name

def starts(prefix):
    cmd=RUN/"commands.log"
    return [e for line in cmd.read_text().splitlines() if (e:=json.loads(line))["event"]=="start" and e["id"].startswith(prefix)]

