"""Admit only matched cycle boundaries and prospectively scored service cases."""
import argparse
import statistics
from collections import defaultdict

from common import *

ARRAY_FIELDS = ("id", "m", "n", "k", "bias", "cycles", "bias_cycles",
                "stall_cycles", "macs", "outputs", "waves")
DMA_FIELDS = ("id", "dir", "bytes", "cycles", "first_stream", "last_stream",
              "status_edge", "bursts", "wire_beats", "stream_beats", "refused_cycles",
              "first_axi", "last_axi")
FREQ_MHZ = {"array": 900, "dma": 600}
CYCLES_PER_BEAT = 1
BUS_BYTES = 32
BURST_BYTES = 4096

def ceildiv(a,b):
    return (a+b-1)//b

def observations(family, group):
    p = RAW / "rtl_simulations" / f"{family}_{group}.log"
    tag, fields = ("ARRAY", ARRAY_FIELDS) if family == "array" else ("DMA", DMA_FIELDS)
    rows = {}
    for line in p.read_text().splitlines():
        if line.startswith(tag+" "):
            values = list(map(int,line.split()[1:]))
            assert len(values) == len(fields), line
            row = dict(zip(fields,values))
            assert row["id"] not in rows and row["cycles"] > 0
            rows[row["id"]]=row
    return rows

def predicted_dma(terms, length):
    beats = ceildiv(length,BUS_BYTES)
    boundaries = ceildiv(length,BURST_BYTES)-1
    return terms["descriptor_to_first_axi_cycles"] + (beats-1)*CYCLES_PER_BEAT + boundaries*terms["cycles_between_bursts"] + terms["last_axi_to_completed_cycles"]

def derive_dma():
    # Observe the first legally accepted beat, final status and the pause between
    # aligned bursts. Only these explicit, per-direction pipeline terms are read.
    groups = [observations("dma", p) for p in ("real_read","real_write","development")]
    all_samples = {i:row for g in groups for i,row in g.items()}
    cost = {}
    for direction, name in enumerate(("dma_read","dma_write")):
        cases = [row for row in all_samples.values() if row["dir"]==direction]
        minimum = next(r for r in cases if r["bytes"]==32)
        split = next(r for r in cases if r["bytes"]==4100)
        assert split["bursts"] == 2
        terms = {"descriptor_to_first_axi_cycles": minimum["first_axi"],
                 "last_axi_to_completed_cycles": minimum["cycles"]-minimum["last_axi"],
                 "cycles_between_bursts": split["last_axi"]-split["first_axi"]-(split["wire_beats"]-1),
                 "development_ids": [r["id"] for r in cases]}
        assert all(v >= 0 for k,v in terms.items() if k!="development_ids"),terms
        for r in cases:
            assert r["bursts"] == ceildiv(r["bytes"],BURST_BYTES) and r["wire_beats"] == ceildiv(r["bytes"],BUS_BYTES)
            p = predicted_dma(terms,r["bytes"])
            if p!=r["cycles"]:
                raise ValueError(f"{name} modeled {p}, observed {r}; decode AXI pipeline traces before sealing")
        cost[name] = terms

    frozen = read(RUN / "configs/RTL_TRIALS.json")
    forecasts = {}
    for group, rows in frozen["dma"].items():
        if group=="control":
            continue
        for item in rows:
            forecasts[str(item["id"])] = predicted_dma(cost[item["kind"]],item["bytes"])
    write(RUN / "derived/FROZEN_DMA_FORECAST.json", {
        "support": "Page-aligned packed, 32 B per beat, 128 beat/4 KiB maximum per burst, AXI RAM staging model, unloaded endpoints.",
        "terms": cost, "forecasts": forecasts,
        "frozen_trials_sha256": sha(RUN/"configs/RTL_TRIALS.json"),
        "keys_requiring_no_holdout": ["data bytes", "bus width", "burst segmentation"],
    })
    print(cost)

def score(composition=False):
    lock = RUN/"configs/RTL_TRIALS.json"
    trials = read(lock)
    forecast = read(RUN/"derived/FROZEN_DMA_FORECAST.json")
    assert sha(lock)==forecast["frozen_trials_sha256"]
    accepted = {"compute":{}, "dma":{}}
    rows = []
    for family in ("array","dma"):
        for group, specs in trials[family].items():
            file = f"raw/P4/rtl_simulations/{family}_{group}.log"
            if composition and group=="holdout" and family=="array":
                file="derived/ARRAY_COMPOSED_REFERENCE.json"
                reference={int(k):v for k,v in read(RUN/file)["array_rows_by_id"].items()}
            elif composition and group=="holdout":
                file="raw/P4/rtl_simulations/dma_holdout_parallel.log"
                reference=observations("dma","holdout_parallel")
            else:
                reference=observations(family,group)
            assert set(reference)=={item["id"] for item in specs}
            for item in specs:
                ref = reference[item["id"]]
                if family == "array":
                    assert [ref[key] for key in ("m","n","k","bias")]==item["shape"]
                    m,n,k,bias = item["shape"]
                    assert ref["macs"] == m*n*k and ref["outputs"] == m*n
                    new = item["structural_nominal_cycles"]
                    key = ",".join(map(str,item["shape"]))
                    category = "compute"
                else:
                    assert ref["dir"]==(item["kind"]=="dma_write") and ref["bytes"]==item["bytes"]
                    new = forecast["forecasts"].get(str(item["id"]))
                    key = f"{item['kind']}:{item['bytes']}"
                    category = "dma"
                if group=="control":
                    new = None
                test_error = (new/ref["cycles"]-1)*100 if new is not None else None
                legacy = item["legacy_cycles"]
                ape = abs(test_error) if test_error is not None else None
                if group in ("real","real_read","real_write","holdout") and ape is not None and ape<=5:
                    accepted[category][key] = {
                        "predicted_cycles": new, "reference_cycles": ref["cycles"],
                        "absolute_pct_error": ape, "case_id": item["id"], "scope": group}
                clock = FREQ_MHZ[family]
                rows.append({"family":family,"group":group,"event_or_case":item["id"],"service_key":key,
                             "clock_MHz_assumed":clock,"P3_cycles":legacy,"RTL_cycles":ref["cycles"],
                             "new_cycles":new,"P3_ns":legacy*1000/clock,"RTL_ns":ref["cycles"]*1000/clock,
                             "new_ns":new*1000/clock if new is not None else None,
                             "P3_signed_pct_error":(legacy/ref["cycles"]-1)*100,
                             "new_abs_pct_error":ape,"file":file})
    write_csv(RUN/"derived/RTL_SERVICE_ERRORS.csv",rows)
    unc = {}
    for family in ("array","dma"):
        held = [r for r in rows if r["family"]==family and r["group"]=="holdout"]
        unc[family] = {"sample_count":len(held),
                       "legacy_mape_pct":statistics.mean(abs(r["P3_signed_pct_error"]) for r in held),
                       "new_mape_pct":statistics.mean(r["new_abs_pct_error"] for r in held),
                       "new_worst_ape_pct":max(r["new_abs_pct_error"] for r in held)}
    real = {r["event_or_case"]:r for r in rows if r["event_or_case"] in (84,85,86)}
    def total(field):
        return sum(v[field] for v in real.values())
    pair = {"P3_serial_no_wait_ns":total("P3_ns"),"RTL_serial_no_wait_ns":total("RTL_ns"),
            "new_serial_no_wait_ns":total("new_ns")}
    pair["P3_signed_pct_error"] = (pair["P3_serial_no_wait_ns"]/pair["RTL_serial_no_wait_ns"]-1)*100
    sources = read(RUN/"derived/REAL_SERVICE_INVENTORY.json")["A"]["paired_events"]
    parent = read(P3/"derived/candidate_A/evaluation_result.json")
    ticks = parent["conditional_event_replay"]["tick_hz"]
    pair["legacy_p3_queue_event86_ns"] = (sources["86"]["start"]-sources["86"]["ready"])*1e9/ticks
    write(RUN/"derived/TIMING_PAIR_84_85_86.json",{
        "pair":pair,"stages":real,"holdout":unc,"stress": [r for r in rows if r["group"]=="control"],
        "holdout_array_mode":"composed independent RTL wave counts plus direct whole-block controls" if composition else "direct RTL full-block clocks",
        "frequency_scope":"Assumed clock conversions retained from P3. RTL timing is cycle-domain only. External service and shared queue timing are outside the latency comparison."
    })
    write(RUN/"derived/SERVICE_ADMISSION.json",{
        "status":"partial_verified_reference_design",
        "support":accepted,
        "array_implementation":"Active output-stationary wave with one local clear, FP32 1-cycle recurrence contract, ideal supplies, 16-wide bias epilogue",
        "dma_implementation":forecast["support"], "dma_terms":forecast["terms"],
        "limit_pct":5,"dda_assumptions": ["Only target-matched declared structural features", "Equal fixed clocks", "Local stage no inter-chip or DRAM penalty"],
        "cpu_d2d_dram_complete_target":None})
    print(real,pair,unc,flush=True)

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("step",choices=["seal_dma","score"])
    cli.add_argument("--composition",action="store_true")
    args=cli.parse_args()
    if args.step=="seal_dma":
        derive_dma()
    else:
        score(args.composition)

if __name__=="__main__":
    main()

