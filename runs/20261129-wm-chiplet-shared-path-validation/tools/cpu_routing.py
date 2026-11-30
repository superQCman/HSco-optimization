"""Route the earlier same-ELF Concorde adapters to this run's immutable CPU slice."""
from copy import deepcopy
from pathlib import Path
import sys

import base
from stage_cpu import NAME, P

sys.path.insert(0,str(base.CPU/"tools"))
import wm_run as old

PLAN=deepcopy(old.PLAN)
LIMIT=PLAN["budget"]
lock=base.read(base.LOCK)
LIMIT.update({
    "retained_bytes":lock["budget"]["retained_bytes"],
    "scratch_bytes":lock["budget"]["scratch_bytes"],
    "max_total_fetched_per_elf":250000,
    "max_binary_roi_instructions":120000,
    "max_serial_uops_per_elf":500000,
    "max_serial_packets_per_elf":500000,
    "max_branch_events":120000,
})
PLAN["holdout"]={"programs":[NAME]}

def elf(name=NAME):
    assert name==NAME
    return P/"guests"/NAME

def tracepath(name=NAME):
    assert name==NAME
    return base.OUT/(NAME+"_functional.json.gz")

def oracle(name=NAME):
    assert name==NAME
    return (P/"guest_output.bin").read_bytes().hex()

for key,value in {"RUN":base.RUN,"RAW":P,"OUT":base.OUT,"WORK":base.WORK,
                  "CONF":base.CONF,"PLAN":PLAN,"LIMIT":LIMIT,
                  "NAME":NAME,"HOLD":[NAME],"DEV":[],"elf":elf,"tracepath":tracepath,"oracle":oracle,
                  "SETTINGS":base.CONF/"CPU_QUEUE_ARCHITECTURES.json"}.items():
    setattr(old,key,value)
