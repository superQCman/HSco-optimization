"""Detailed reference and native timing; target labels are inaccessible to forecast.py."""
from collections import Counter
from statistics import median
import struct
from time import perf_counter_ns
from paths import *

sys.path.insert(0,str(TRI/"tools"))
import wm_run as previous
from hpcg_labels import committed_macros, first_in_region

role,name,*args=sys.argv[1:]
case=CASES[name]
raw=RAW/name
out=OUT/name
elf=raw/"guests"/name
expected=raw/"guest_output.bin"

def measure(q):
    assert role==("cal" if case["split"]=="calibration" else "test")
    if role=="test":
        assert q in LOCK["test_sq"]
        seal=read(OUT/"PREDICTION_SEAL.json")
        verify(seal["input_pins"])
        assert str(q) in seal["predictions"][name]
    else:
        assert q in LOCK["calibration_sq"]
        assert not any(v["id"].startswith("job_test_") for v in ledger())
    pred=read(out/"analytical.json")
    assert str(q) in pred["points"] and sha(elf)==read(out/"arithmetic_parity.json")["elf_sha256"]
    folder=raw/f"sq{q}"
    folder.mkdir()
    cmd=[GEM,"-d",folder,JOINT/"tools/run_o3_sq.py",CONF/"ARCH.json",f"sq{q}",elf,
         expected,previous.PROBE,JOINT/"runtime/work/sq_probe.so",LOCK["budget"]["probe_max_records_per_run"]]
    t=perf_counter_ns()
    run=call(cmd,capture_output=True,text=True)
    proc_wall=(perf_counter_ns()-t)/1e9
    (folder/"stdout.log").write_text(run.stdout)
    (folder/"stderr.log").write_text(run.stderr)
    marker=next(json.loads(line) for line in run.stdout.splitlines() if line.startswith('{"profile":'))
    period=marker["clock_period_ps"]; cycles=marker["cycles"]; lo=marker["start_ps"]; hi=marker["end_ps"]
    assert period==500 and hi-lo==period*cycles and marker["profile"]==f"sq{q}"
    assert expected.read_bytes()==(folder/"result.bin").read_bytes()
    ini=previous.config_dict((folder/"config.ini").read_text())
    assert int(ini["system.cpu"]["SQEntries"])==q and int(ini["system.clk_domain"]["clock"])==period
    # Compare every retired architectural instruction and write-part count, not just totals.
    trace=read(out/(name+"_functional.json.gz"))
    tx=read(out/"qualified_body_transactions.json.gz")
    data={"trace_begin_tick":0,"roi_begin_tick":lo,"roi_end_tick":hi,"ticks_per_cycle":period,"probe_records":marker["commit_observer_records"]}
    commits=iter(committed_macros(folder/"commits.gz",data,set()))
    row=first_in_region(commits,trace["roi"][0])
    for inst,mem in zip(trace["instructions"],tx):
        assert row[0]==inst["pc"] and row[2]==sum(part[4] for part in mem)
        row=next(commits)
    assert len(tx)==len(trace["instructions"]) and row[0]==trace["roi"][1]
    for _ in commits: pass
    counts=Counter()
    with gzip.open(folder/"stores.gz","rb") as fp:
        for tick,seq,addr,key,size,occ,aux,flag in struct.iter_unpack("<QQQQIHBB",fp.read()):
            if flag==ord("Q") and lo<tick<=hi: counts[occ]+=1
    assert sum(counts.values())==cycles and max(counts)<=q
    save(folder/"evidence.json",{"role":role,"case":name,"sq":q,"cycles":cycles,"target_ns":cycles*period/1000,
        "target_period_ps":period,"gem5_wall_s":proc_wall,"simulated_body_host_s":marker["target_roi_host_ns"]/1e9,
        "max_physical_sq":max(counts),"cycles_with_sq_full":counts[q],"physical_sq_histogram":counts,
        "matched_region_macros":len(tx),"matched_store_uops":sum(z[4] for g in tx for z in g),
        "elf_sha256":sha(elf),"output_sha256":sha(folder/"result.bin"),"actual_profile_ini_sha256":sha(folder/"config.ini")})
    print(name,q,cycles,"cycles, matched retired stream; max physical SQ",max(counts),flush=True)

def native():
    assert (OUT/"PREDICTION_SEAL.json").exists()
    unit=struct.Struct("<4q")
    n=LOCK["budget"]["native_timing_batches_per_case"]
    run=call([elf,"native","timing"],capture_output=True)
    assert not run.stderr and run.stdout[n*unit.size:]==expected.read_bytes()
    rows=[]
    for i,(a,b,c,d) in enumerate(unit.iter_unpack(run.stdout[:n*unit.size])):
        assert 0<a<b<c<d
        rows.append((i,b-a,d-c))
    with (raw/"native_intervals.csv").open("x",newline="") as f:
        w=csv.writer(f); w.writerow(["batch","raw_ns","empty_bracket_ns"]); w.writerows(rows)
    save(out/"xeon.json",{"batches":n,"raw_batch_ns_median":median(r[1] for r in rows),
        "empty_ns_median":median(r[2] for r in rows),"calls_per_batch":LOCK["timed_calls"],
        "same_elf_sha256":sha(elf),"clock":"CLOCK_MONOTONIC_RAW", "gem5_calibration_input":False})
if role=="native": native()
else: measure(int(args[0]))
