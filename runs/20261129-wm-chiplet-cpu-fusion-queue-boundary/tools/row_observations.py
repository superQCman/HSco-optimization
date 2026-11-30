"""Partition stored, already-paid matched gem5 probe logs on real committed row-call stores."""
import gzip
import re
import struct
from ctx import *
def extract():
    prev=RUNS/"20261129-wm-chiplet-cpu-fusion-efficiency"; directory=prev/"raw/P4"
    inputs=[directory/"suite137/disasm",JOINT/"tools/sq_probe.cc"]
    disasm=inputs[0].read_text()
    def calls_in(fn,callee):
        body=disasm.split(f" <{fn}>:\n",1)[1].split("\n\n",1)[0]
        return [int(x,16) for x in re.findall(r"^\s*([0-9a-f]+):[^\n]*\bcall\s+[0-9a-f]+\s+<"+callee+r">",body,re.M)]
    row_pc,=calls_in("evaluate","layernorm_row");first,second=calls_in("run_guest","evaluate")
    expected=[first,row_pc,row_pc,row_pc,second,row_pc,row_pc,row_pc]
    names=["begin","pass1_call","p1_row1","p1_row2","p1_row3","pass2_call","p2_row1","p2_row2","p2_row3","end"]
    raw={};details={}
    for q in (16,32):
        folder=directory/f"short_ln_sq{q}";paths=[folder/"measurement.json",folder/"stores.gz"];inputs+=paths
        bounds=read(paths[0]);lo=bounds["begin"];hi=bounds["end"];markers=[]
        for tick,seq,pc,req,size,occupancy,squashed,kind in struct.iter_unpack("<QQQQIHBB",gzip.decompress(paths[1].read_bytes())):
            if lo<=tick<hi and kind==ord("C") and not squashed and pc in expected:
                markers.append((tick,pc,seq))
        if [v[1] for v in markers]!=expected:
            return {"status":"unresolved","reason":"Marker sequence does not match two invocations of three actual rows.","q":q,"records":markers,"pins":pins(inputs)}
        ticks=[lo]+[z[0] for z in markers]+[hi];assert all((b-a)%500==0 and b>=a for a,b in zip(ticks,ticks[1:]))
        durations=[(b-a)//500 for a,b in zip(ticks,ticks[1:])];assert sum(durations)==bounds["cycles"]
        raw[q]=durations;details[q]={"total":sum(durations),"boundaries_ps":ticks,"dynamic_seq_and_pc":[[z[2],hex(z[1])] for z in markers]}
    intervals=[{"from":a,"to":b,"q16_cycles":x,"q32_cycles":y,"signed_gain":x-y} for a,b,x,y in zip(names,names[1:],raw[16],raw[32])]
    assert sum(v["signed_gain"] for v in intervals)==details[16]["total"]-details[32]["total"]
    intra=[v for v in intervals if v["from"][0:2]==v["to"][0:2] and "row" in v["from"] and "row" in v["to"]]
    assert len(intra)==4
    return {"status":"verified","seed":137,"case":"s0_e21","two_measured_invocations":True,"rows_per_invocation":3,"pins":pins(inputs),
        "direct_cycles_by_q":details,"marker_intervals":intervals,"between_consecutive_row_calls_cycles_gain":[v["signed_gain"] for v in intra],
        "signed_gain_total":sum(v["signed_gain"] for v in intervals),"limit":"Committed call-store timestamps delimit the observed interval. They do not identify the causal reason for each cycle or isolate pipeline drain from the last row. These are historic seed137 probes, checked against the same-length candidate intervals now seen on seed139. No new timing samples or coefficients entered the primary forecast."}

