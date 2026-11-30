"""Finite-queue transfer and blinded, equal-observation alternatives."""
from bisect import bisect_left
from ctx import *
from forecast import structural, entry, fraction, reference, interpolate, diagnostic
DEV=LOCK["development_seed"]
TEST=LOCK["holdout_seed"]
SIM_METHODS=("sim_inverse","sim_nearest","sim_linear","sim_upper")
def bracket(grid,q):
    i=bisect_left(grid,q)
    if i==0:return grid[0],grid[0]
    if i==len(grid):return grid[-1],grid[-1]
    if grid[i]==q:return q,q
    return grid[i-1],grid[i]
def estimate(values,q):
    lo,hi=bracket(sorted(values),q);a,b=values[lo],values[hi]
    if lo==hi:return dict.fromkeys(SIM_METHODS,a)
    return {"sim_inverse":interpolate(a,b,fraction(1/q,1/lo,1/hi)),
            "sim_linear":interpolate(a,b,fraction(q,lo,hi)),
            "sim_nearest":a if q-lo<hi-q else b,"sim_upper":b}
def collect():
    dev={c["family"]:c for c in read(P2/str(DEV)/"cases.json")}
    target=read(P2/str(TEST)/"cases.json")
    streams={q:reference(RAW/f"cal_sq{q}/reference.json") for q in LOCK["cal_sq"]+LOCK["full_probes"]}
    assert all(set(streams[q])=={dev[k]["id"] for k in ("ln_small","ln_mid","ln_full")} for q in LOCK["full_probes"])
    row={int(n):{int(q):v for q,v in grid.items()} for n,grid in read(OUT/"ROW_LABELS.json")["cycles"].items()}
    assert all(row[2][q]==streams[q][dev["ln_small"]["id"]] for q in set(row[2])&set(streams))
    return dev,target,streams,row

def transfer_inputs(c,dev,g,row):
    family=c["family"]
    if family in ("ln_small","ln_mid"):
        return {**dev["ln_small"],"rows":c["rows"]},row[c["rows"]]
    d=dev[family]
    return d,{q:rows[d["id"]] for q,rows in g.items() if d["id"] in rows}

def sim_only():
    dev,target,g,row=collect();result={}
    for c in target:
        d,grid=transfer_inputs(c,dev,g,row)
        ratio=c["rows"]/d["rows"]
        cells={}
        for q in LOCK["sq"]:
            sample={k:ratio*x for k,x in estimate(grid,q).items()}
            sample["sim_family"]=sample["sim_inverse" if c["family"].startswith("ln") else "sim_upper"]
            cells[str(q)]=sample
        result[c["id"]]=cells
    return result

def forecast(folder,mode):
    dev,target,g,row=collect()
    layouts={s:read(folder/f"layout_{mode}_{s}.json") for s in (DEV,TEST)}
    factor=read(folder/f"factor_layout_{mode}.json")
    shapes={f:read(folder/f"{mode}_{f}.json")["points"] for f in ("cal_ln","cal_mul")}
    shapes["template_accesses"]={f:layouts[DEV]["cases"][dev[k]["id"]] for f,k in (("cal_ln","ln_small"),("cal_mul","mul_small"))}
    baseline=sim_only(); out={}
    dx=layouts[DEV]["stack"]["second_miss"];tx=layouts[TEST]["stack"]["second_miss"]
    for c in target:
        key=c["family"];cid=c["id"];ls=key.startswith("ln")
        d,grid=transfer_inputs(c,dev,g,row)
        dc=factor[str(c["rows"])] if key in ("ln_small","ln_mid") else layouts[DEV]["cases"][d["id"]]
        tc=layouts[TEST]["cases"][cid]; scale=c["rows"]/d["rows"]
        cadence=grid[32]/sum(dc[4:])
        de=lambda q:entry(dx,q,cadence)
        te=lambda q:entry(tx,q,cadence)
        da={q:structural(d,q,dc,shapes) for q in LOCK["sq"]}
        adjusted={q:v-de(q) for q,v in grid.items()}
        legacydev=dev["ln_small"] if key in ("ln_small","ln_mid") else dev[key]
        ld=layouts[DEV]["cases"][legacydev["id"]]
        lg=row[2] if key in ("ln_small","ln_mid") else grid
        lg={q:v for q,v in lg.items() if q!=16}
        cells={}
        for q in LOCK["sq"]:
            ta=structural(c,q,tc,shapes)
            f=fraction(da[q],da[4],da[32])
            def anchors(once):
                left=grid[4]-da[4]-(de(4) if once else 0)
                right=grid[32]-da[32]-(de(32) if once else 0)
                return ta+scale*interpolate(left,right,f)+(te(q) if once else 0)
            if ls:
                v=estimate(adjusted,q)["sim_inverse"]
                val=ta+scale*(v-da[q])+te(q)
                off=ta+scale*(estimate(grid,q)["sim_inverse"]-da[q])
                shadow=ta+scale*(estimate({k:z for k,z in adjusted.items() if k!=16},q)["sim_inverse"]-da[q])+te(q)
                legacy=ta+c["rows"]/legacydev["rows"]*(estimate(lg,q)["sim_inverse"]-structural(legacydev,q,ld,shapes))+te(q)
            else:
                val=anchors(True);off=anchors(False);shadow=legacy=val
            two=estimate({4:grid[4],32:grid[32]},q)
            cells[str(q)]={"two_point_inverse":scale*two["sim_inverse"],"two_point_family":scale*two["sim_inverse" if ls else "sim_upper"],"fused":val,"pure":ta+te(q),"no_entry":off,"row_scaled":legacy,"without_exact16":shadow,"two_anchor_fused":anchors(True),
                **baseline[cid][str(q)],"target_resource":ta,"development_resource":da[q],"entry_once":te(q),
                "source_rows":d["rows"],"row_ratio":scale,"anchor_q":list(bracket(sorted(grid),q))}
            assert all(cells[str(q)][k]>0 for k in ("fused","pure","row_scaled","without_exact16",*SIM_METHODS))
        out[cid]=cells
    assert len(out)==66 and sum(map(len,out.values()))==396
    return out

def novelty():
    prev=RUNS/"20261129-wm-chiplet-cpu-fusion-queue-boundary"
    old=read(prev/"derived/layout_reuse_139.json")["cases"]
    layout=read(OUT/f"layout_reuse_{TEST}.json")["cases"]
    case=read(P2/str(TEST)/"cases.json")
    from collections import Counter
    geom=Counter((c["family"],c["rows"]) for c in case)
    mids=[c for c in case if c["family"]=="ln_mid"]
    absent=[c["id"] for c in mids if layout[c["id"]] not in old.values()]
    assert len(mids)==len(absent)==22 and all(c["rows"]==24 and c["files"][0]["size"]==49152 for c in mids)
    bins={}
    for c in case:
        v=layout[c["id"]];bins.setdefault(f"{c['family']}_{c['rows']}",set()).add(tuple(v))
    save(OUT/"MEMORY_NOVELTY.json",{"previous_seed":139,"comparative_reference":"static ELF ordered operand cache replay only; independently confirm CPU reference after unblinding","geometry":{f"{f}_{n}":v for (f,n),v in geom.items()},"full_24_row_cases_with_previously_absent_cache_counts":absent,"examples":{k:[list(s) for s in sorted(a)[:3]] for k,a in bins.items()},"l1_bytes":32768,"new_input_bytes":49152,"new_output_bytes":49344})

def seal():
    assert not list(RAW.glob("direct_sq*")) and not (RAW/"diagnostic_launches.jsonl").exists()
    verify(read(R/"manifest.start.json")["pins"])
    novelty()
    fs=[R/"manifest.start.json",R/"record.py",*CONF.glob("*.json"),*[R/"tools"/(f+".py") for f in ("ctx","start","capture","build_guest","factorial","batch","whole_o3","prediction","sweep","forecast","shape_model","cold","cold_stage","entry_control","entry_o3","entry_test","layout")],R/"tools/suite.c",R/"tools/memory.cpp",TMP/"memory",TMP/"row.pattern",GEM,OUT/"ROW_LABELS.json",OUT/"ROW_FACTORIAL.json",OUT/"MEMORY_NOVELTY.json",OUT/"COLD_REBUILD.json",OUT/"BENCH_reuse.json",OUT/"predictions_reuse.json",OUT/"predictions_simple.json",OUT/"factor_layout_reuse.json"]
    for s in (DEV,TEST):
        fs.extend([P2/str(s)/f for f in ("identity.json","cases.json","trajectory.json")])
        fs.extend([OUT/f"layout_reuse_{s}.json",RAW/f"suite{s}/walker",RAW/f"suite{s}/parity.json"])
    for q in LOCK["cal_sq"]+LOCK["full_probes"]:
        fs.extend([RAW/f"cal_sq{q}"/f for f in ("reference.json","verified.json")])
    for count in LOCK["row_counts"]:
        fs.extend([RAW/f"factorial/n{count}/identity.json",*[RAW/f"factorial/n{count}/sq{q}/verified.json" for q in LOCK["row_probes"]]])
    for f in ("cal_ln","cal_mul"):
        fs.extend([OUT/f"reuse_{f}.json",*[TMP/"cold/derived"/f/k for k in (f+".ir.gz",f+"_functional.json.gz",f+"_body_uops.tsv.gz","qualified_body_transactions.json.gz","schedule.txt")]])
    fs.extend([TMP/"cold/tools/continuous_events",OLD/"configs/TIMING.json",ROOT/"runs/20261128-wm-chiplet-p4-concorde-commit-release/configs/SERVICE_AND_RELEASE.json",OLD/"raw/P4/cal_mul/sq4/stdout.log",OLD/"raw/P4/cal_mul/sq32/stdout.log"])
    z=read(OUT/"predictions_reuse.json");simple=read(OUT/"predictions_simple.json")
    assert all(all(z[i][q][k]==v for k,v in rec.items()) for i,cells in simple.items() for q,rec in cells.items())
    save(OUT/"FORECAST_SEAL.json",{"utc":datetime.now(timezone.utc).isoformat(),"holdout_seed":TEST,"development_seed":DEV,"pins":pins(fs),"predictions":z,"diagnostics":diagnostic()})
if __name__=="__main__":
    if sys.argv[-1]=="simple":save(OUT/"predictions_simple.json",sim_only())
    else:seal()
