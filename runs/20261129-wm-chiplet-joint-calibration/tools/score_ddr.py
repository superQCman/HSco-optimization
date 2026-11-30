"""Reconcile backend records and score the frozen DDR service predictions."""
from collections import defaultdict
from statistics import mean
from common import *

PERIOD_PS = 682
FIELDS = ("case_id","tile","write","length_B","base_B","ready_cycle","first_accept",
          "last_accept","last_response","lines","accepted","completed","backpressure",
          "activations","precharges")

def ceildiv(value, width):
    return (value+width-1)//width

def prior_ns(length, hw):
    return (hw["dram_setup_cycles"]+ceildiv(length,hw["dram_bytes_per_cycle"]))*1e9/hw["dram_hz"]

def projected_cycles(lock, mapper, direction, length):
    config=lock["analytic_candidate"]
    first=config[direction+"_start_cycles"]
    channel_lines=ceildiv(ceildiv(length, 64), 2)
    return first+(channel_lines-1)*config["cadence_cycles"][mapper]

def percent(estimate, reference):
    return (estimate/reference-1)*100

def load_rows(mapper, cases):
    by_case=defaultdict(list)
    source=RAW/f"ddr_cases_{mapper}.log"
    for line in source.read_text().splitlines():
        label,*values=line.split()
        assert label=="DDR" and len(values)==len(FIELDS),line
        row=dict(zip(FIELDS,map(int,values)))
        by_case[row["case_id"]].append(row)
    assert set(by_case)=={case["id"] for case in cases}
    for case in cases:
        rows=by_case[case["id"]]
        assert len(rows)==len(case["requests"])
        for row, request in zip(rows,case["requests"]):
            assert all(row[k]==request[k] for k in ("tile","length_B","base_B","ready_cycle"))
            assert row["write"]==int(request["direction"]=="write")
            assert row["lines"]==row["accepted"]==row["completed"]==ceildiv(row["length_B"],64)
            assert row["last_response"]>row["last_accept"]>=row["first_accept"]>=row["ready_cycle"]
            row["service_cycles"]=row["last_response"]-row["first_accept"]
        assert not case["serial"] or all(q["last_response"]<=p["first_accept"] for q,p in zip(rows,rows[1:]))
    return by_case

def main():
    lock=read(CONF/"STORAGE_REFERENCE_LOCK.json")
    verify_pins(lock["input_sha256"])
    hw=read(P3/"configs/effective_A.json")["effective"]["hardware"]
    all_singles=[]
    pairs=[]
    scores={}
    for mapper in lock["mappers"]:
        source=load_rows(mapper,lock["cases"])
        assert sum(r["lines"] for rows in source.values() for r in rows)==lock["isolated_and_pair_lines_per_mapper"]
        singles={}
        for case in lock["cases"]:
            if len(case["requests"])!=1:
                continue
            r,=source[case["id"]]
            assert r["first_accept"]==r["ready_cycle"]==0
            direction=case["requests"][0]["direction"]
            length=r["length_B"]
            predicted=projected_cycles(lock,mapper,direction,length)
            predicted_old=prior_ns(length,hw)
            actual=r["service_cycles"]*PERIOD_PS/1000
            row={"mapper":mapper,"group":case["group"],"direction":direction,**r,
                 "new_analytical_cycles":predicted,"prior_ns":predicted_old,"reference_ns":actual,
                 "prior_signed_pct":percent(predicted_old,actual),"new_signed_pct":percent(predicted,r["service_cycles"])}
            singles[r["tile"],direction,length]=row
            all_singles.append(row)
        scores[mapper]={}
        for direction in ("read","write"):
            scores[mapper][direction]={}
            for split in ("diagnosis_length","heldout_length"):
                rows=[row for row in singles.values() if row["group"]==split and row["direction"]==direction]
                assert rows
                prior=[abs(row["prior_signed_pct"]) for row in rows]
                new=[abs(row["new_signed_pct"]) for row in rows]
                scores[mapper][direction][split]={"N_tile_keys":len(rows),"N_lengths":len({r["length_B"] for r in rows}),
                  "prior_MAPE_pct":mean(prior),"prior_max_abs_pct":max(prior),"structural_MAPE_pct":mean(new),
                  "structural_max_abs_pct":max(new),"reference_admits_structural_service":max(new)<=5 if split=="heldout_length" else None}
        for case in lock["cases"]:
            if case["group"]!="real_dual_tile_read":
                continue
            a,b=source[case["id"]]
            solo=[singles[row["tile"],"read",row["length_B"]] for row in (a,b)]
            ref_span=max(a["last_response"],b["last_response"])
            p3_span_ns=sum(row["prior_ns"] for row in solo) if case["serial"] else None
            pair={"mapper":mapper,"case_id":case["id"],"hardware":case["hardware"],"op":case["op"],
               "step":case["step"],"branch":case["branch"],"mode":"serial" if case["serial"] else "concurrent",
               "tile0_size_B":a["length_B"],"tile1_size_B":b["length_B"],
               "tile1_wait_to_first_accept_ns":b["first_accept"]*PERIOD_PS/1000,
               "tile1_first_to_last_response_ns":b["service_cycles"]*PERIOD_PS/1000,
               "whole_pair_span_ns":ref_span*PERIOD_PS/1000,
               "cold_serial_proxy_ns":sum(row["reference_ns"] for row in solo),
               "prior_serial_span_ns":p3_span_ns,
               "prior_serial_pair_signed_pct":percent(p3_span_ns,ref_span*PERIOD_PS/1000) if p3_span_ns else None,
               "activations":a["activations"]+b["activations"],
               "precharges":a["precharges"]+b["precharges"],"backpressure":a["backpressure"]+b["backpressure"]}
            pairs.append(pair)
    out=write(OUT/"DDR_SERVICE_ADMISSION.json",{"component":"DDR service at request boundaries",
       "preset":lock["preset"],"reference":"Stock controller, 2 channels, packed aligned staging, isolated requests and direct dual-Tile pairs.",
       "sample_scope":"No whole-system model or DDR part is calibrated. Any direction admission applies at most to the declared isolated packed address policy.",
       "map_direction_scores":scores,"raw":pins([RAW/f"ddr_cases_{m}.log" for m in lock["mappers"]])})
    write_csv(OUT/"DDR_SERVICE_ERRORS.csv", all_singles)
    write_csv(OUT/"DDR_REAL_DUAL_TILE.csv",pairs)
    for mapper, options in scores.items():
        for direction, split in options.items():
            print(mapper,direction,split["heldout_length"],flush=True)

if __name__=="__main__":
    main()

