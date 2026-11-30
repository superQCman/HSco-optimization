"""Freeze DDR request identities, holdouts and direct reference costs before measurement."""
from collections import Counter
from common import *

MAPPERS = ("RoBaRaCoCh", "MOP4CLXOR")
BASE = 2**21
BURST = 64

def line_count(row):
    return (row["length_B"] + BURST - 1) // BURST

def descriptor(tile, direction, length, ready=0):
    return {"tile":tile, "direction":direction, "length_B":length,
            "base_B":tile*BASE, "ready_cycle":ready}

def main():
    path=OUT/"WINDOW_NEUTRAL_WORK.json"
    window=read(path)
    tracks=window["tracks"]
    keys=sorted({(b["tile"], d, b[d+"_B"]) for t in tracks.values() for rows in t["classes"].values()
                 for b in rows for d in ("read", "write")})
    sizes=sorted({(d,s) for _,d,s in keys})
    cases=[]
    def new(group, mode, rows, **info):
        cases.append({"id":len(cases)+1,"group":group,"serial":mode=="one_descriptor",
                      "requests":rows, **info})
    for tile, d, s in keys:
        held = int(hashlib.sha256(f"{d}:{s}".encode()).hexdigest()[:8], 16) % 3 == 0
        new("heldout_length" if held else "diagnosis_length", "one_descriptor", [descriptor(tile,d,s)])
    sets={"diagnostic": [], "direct_ops": {}}
    for label, track in tracks.items():
        lookup={s["op"]:s["recipe"] for s in track["sequence"]}
        for item in window["local_strata"]:
            recipe=lookup[item["op"]]
            rows=track["classes"][recipe]
            first=[next(b for b in rows if b["tile"]==t) for t in (0,1)]
            order=[descriptor(b["tile"], "read", b["read_B"]) for b in first]
            for mode in ("one_descriptor","concurrent"):
                new("real_dual_tile_read",mode,order,hardware=label,op=item["op"],step=item["step"],
                    branch=item["branch"], recipe=recipe)
            sets["direct_ops"][recipe]=sum(line_count(descriptor(b["tile"], d, b[d+"_B"]))
                                           for b in rows for d in ("read","write"))
            sets["diagnostic"].append({"hardware":label,"op":item["op"],"step":item["step"],
                                       "branch":item["branch"],"recipe":recipe})
    num_lines=sum(line_count(row) for case in cases for row in case["requests"])
    direct_lines=sum(sets["direct_ops"].values())
    limit=read(CONF/"ROUND_GATE.json")["queue_budgets"]["storage_and_reference"]
    # Allow a rerun after a failed technical check, but only up to the existing aggregate cap.
    assert len(sizes)<=limit["cap_unique_length_direction_pairs"]
    assert len(MAPPERS)*(num_lines+direct_lines)<=limit["cap_independent_reference_transactions"]
    assert all(row["length_B"]<BASE for case in cases for row in case["requests"])
    with (CONF/"DDR_CASES.txt").open("x") as f:
        for case in cases:
            print(case["id"],len(case["requests"]),int(case["serial"]),file=f)
            for d in case["requests"]:
                print(d["tile"],int(d["direction"]=="write"),d["length_B"],d["base_B"],d["ready_cycle"],file=f)
    cfg="""Frontend:
  impl: GEM5
  clock_ratio: 1
MemorySystem:
  impl: GenericDRAM
  clock_ratio: 1
  DRAM:
    impl: DDR4
    org:
      preset: DDR4_8Gb_x8
      channel: 2
      rank: 1
    timing:
      preset: DDR4_2933W
  Controller:
    impl: Generic
    Scheduler:
      impl: FRFCFS
    RefreshManager:
      impl: AllBank
    RowPolicy:
      impl: OpenRowPolicy
    plugins:
      - ControllerPlugin:
          impl: JointSourceCommandProbe
  AddrMapper:
    impl: MAPPER
"""
    for mapper in MAPPERS:
        with (CONF/f"DDR_{mapper}.yaml").open("x") as f:
            f.write(cfg.replace("MAPPER",mapper))
    path_pins=[path,CONF/"DDR_CASES.txt",*(CONF/f"DDR_{m}.yaml" for m in MAPPERS)]
    write(CONF/"STORAGE_REFERENCE_LOCK.json",{
        "input_sha256":pins(path_pins),
        "mappers":MAPPERS, "preset":"DDR4_2933W", "component_reference":"Ramulator2 v2.0a",
        "tile_regions_stride_B":BASE, "line_B":BURST, "ddr_period_ps":682,
        "cycles_from_accept_to_read":"Official controller callbacks",
        "cycles_from_accept_to_write":"Observed final WR command plus nCWL+nBL to completion of data transfer",
        "case_generators":{"diagnosis_and_holdout":"All exact (Tile, direction, byte length) keys; group by direction/size hash before any DDR measurement.",
                           "local_pair":"First real read from each Tile at common ready boundary. Serialized hold-the-memory-state vs concurrent admission control.",
                           "direct_recipe":"Retain live DDR commands and row state across every descriptor at its independent schedule's actual admission, within each selected whole operator.",
                           "full_reference":"Same actual recipes independently scheduled with cold isolated descriptor costs in each clock phase and warm error separately tested. Independent CPU timing exists for one ROI only."},
        "analytic_candidate":{"read_start_cycles":45,"write_start_cycles":41,
                              "equation":"1 edge after external submission + nRCD + nCL/nCWL + nBL + (ceil(line_count/2)-1) * cadence",
                              "cadence_cycles":{"RoBaRaCoCh":8,"MOP4CLXOR":4},
                              "operating_range":"Each streaming request alone, two channels, aligned packed regions; approximates row transitions and controller policy. No fitted parameters.",
                              "unit_gate":"Every heldout exact key within 5% for a mapper/direction before admission.",
                              "prior_equation":"30 + ceil(payload_B/64) at 750 MHz"},
        "unique_lengths_by_direction":len(sizes),
        "counts_by_case_group":dict(Counter(case["group"] for case in cases)),
        "isolated_and_pair_lines_per_mapper":num_lines,
        "direct_lines_per_mapper":direct_lines,
        "all_planned_reference_lines":len(MAPPERS)*(num_lines+direct_lines),
        "cases":cases,**sets})
    print("frozen",len(cases),"cases per mapper, distinct direction/size",len(sizes),
          "and",len(sets["direct_ops"]),"complete stratum recipes;",
          len(MAPPERS)*(num_lines+direct_lines),"transactions across both policies")

if __name__=="__main__":
    main()

