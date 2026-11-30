"""Stage real Tile streams, seal the structural forecast and run pinned RTL."""
import argparse
import subprocess
import sys
from time import perf_counter_ns

from base import *
sys.path.insert(0,str(P3/"model_snapshot"))
from mapping import gemm, blocks, block_bytes

VENDOR=NPU/"sources/vendor"
MODULES=VENDOR/"iverilog/usr/lib/x86_64-linux-gnu/ivl"
IVERILOG=VENDOR/"iverilog/usr/bin/iverilog"
VVP=VENDOR/"iverilog/usr/bin/vvp"
AXI=VENDOR/"verilog-axi"
PLAN=read(LOCK)
LABELS=("tail_A","replan_A","replan_B")
SOURCE=RAW/"P2/same_trajectory_operands"
DUT=WORK/"tb_shared_path.sv"
FORECAST=CONF/"NPU_PREDICTION_SEAL.json"

def ceildiv(x,n):
    return (x+n-1)//n

def arrays():
    found={}
    with (NPU/"derived/RTL_SERVICE_ERRORS.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            if row["family"]=="array" and row["group"] in ("real","holdout"):
                found[tuple(map(int,row["service_key"].split(",")))]=int(row["RTL_cycles"])
    assert len(found)==20
    return found

def get_actual(capture,label):
    p=SOURCE/capture["file"]
    assert sha(p)==capture["sha256"],label
    return p.read_bytes()

def submat(data,width,r0,r1,c0,c1):
    return b"".join(data[4*(r*width+c0):4*(r*width+c1)] for r in range(r0,r1))

def pack_one(case, op, label, h, arrays_cycles, actual, lowered):
    hw=h["effective"]["hardware"]
    policy=h["effective"]["policy"]
    spec=gemm(op["name"],[(v["shape"],v["dtype"]) for v in op["inputs"]],op["scalars"])
    assert spec.batch==1 and spec.bias
    bias,left,right,out=actual
    rows=[]
    data_ptr=0
    with (WORK/f"{case}.memh").open("x") as data:
        def append(buf):
            nonlocal data_ptr
            index=data_ptr
            data_ptr+=ceildiv(len(buf),4096)*4096
            print(f"@{index//32:x}",file=data)
            for p in range(0,len(buf),32):
                print(buf[p:p+32].ljust(32,b"\0")[::-1].hex(),file=data)
            return index
        for i,((_,m0,m1,n0,n1),arch) in enumerate(zip(blocks(spec,hw,policy),lowered)):
            m,n,k=m1-m0,n1-n0,spec.k
            rd=(submat(left,k,m0,m1,0,k)+submat(right,spec.n,0,k,n0,n1)+bias[4*n0:4*n1])
            wr=submat(out,spec.n,m0,m1,n0,n1)
            terms=block_bytes(m,n,k,True)
            assert len(rd)==sum(terms[:3])==arch["read_B"] and len(wr)==terms[3]==arch["write_B"]
            assert arch["shape"]==[m,n,k,1] and arch["tile"]==i%2
            a=arrays_cycles[m,n,k,1]
            assert 32*(ceildiv(len(rd),32)+ceildiv(len(wr),32))<=hw["npu_sram_bytes_per_tile"]
            rows.append({"block":i,"tile":i%2,"shape":[m,n,k,1],"read_B":len(rd),"write_B":len(wr),
                         "read_addr":append(rd),"write_addr":append(wr),"array_cycles":a,
                         "array_wait":ceildiv(a*hw["dma_hz"],hw["npu_hz"]),
                         "real_read_sha256":hashlib.sha256(rd).hexdigest(),
                         "real_write_sha256":hashlib.sha256(wr).hexdigest()})
    assert data_ptr<=2**24 and len(rows)==len(lowered) and len(rows)==len(list(blocks(spec,hw,policy)))
    config=ceildiv(hw["npu_config_cycles"]*hw["dma_hz"],hw["npu_hz"])
    with (WORK/f"{case}.txt").open("x") as cases:
        print(len(rows),hw["npu_sram_bytes_per_tile"],config,file=cases)
        for b in rows:
            print(*(b[x] for x in ("read_B","write_B","read_addr","write_addr","array_wait")),file=cases)
    return {"op":op["event_id"],"hardware":label,"sram_B":hw["npu_sram_bytes_per_tile"],
            "geometry":rows,"config_wait_dma_cycles":config,"dma_hz":hw["dma_hz"]}

def schedule(recipe,release_gap):
    """Independent arithmetic on descriptors. The reference is the actual AXI beat test."""
    rows=recipe["geometry"]
    cfg=recipe["config_wait_dma_cycles"]
    available=0
    waiting=[(cfg,0,0),(cfg,1,0)]
    sink=[]
    while waiting:
        candidate=min(waiting,key=lambda item:(item[0],item[1]%2))
        waiting.remove(candidate)
        ready,block,write=candidate
        b=rows[block]
        length=b["write_B" if write else "read_B"]
        d=ceildiv(length,32)
        bursts=ceildiv(length,4096)
        # Verified local datapath: 4 cycles to first beat, a one-cycle gap
        # across aligned 4 KiB bursts and two cycles from final beat to status.
        service=4+(d-1)+(bursts-1)+2
        begin=max(ready,available)
        end=begin+service
        available=end+release_gap
        sink.append({"block":block,"tile":block%2,"write":write,"bytes":length,
                     "ready":ready,"accept":begin,"complete":end,"beats":d,"bursts":bursts})
        if not write:
            waiting.append((end+b["array_wait"],block,1))
        elif block+2<len(rows):
            waiting.append((end+cfg,block+2,0))
    return sink

def prepare():
    assert not started("rtl_shared_")
    identities=read(SOURCE/"identity.json")
    assert identities["exact_prefix"]["bitwise_rollout_match"]
    raw=read(JOINT/"derived/WINDOW_NEUTRAL_WORK.json")
    ir=read(LOGIC)
    identities=identities["tensors"]
    cases={}
    for name in LABELS:
        label=name[-1]
        op_id=5 if name.startswith("tail") else 2071
        entry=next(x for x in raw["tracks"][label]["sequence"] if x["op"]==op_id)
        recipe=raw["tracks"][label]["classes"][entry["recipe"]]
        if name=="tail_A":
            b_track=raw["tracks"]["B"]
            ident=next(x["recipe"] for x in b_track["sequence"] if x["op"]==5)
            assert recipe==b_track["classes"][ident]
        cfg=read(P3/f"configs/effective_{label}.json")
        actual=[get_actual(row,op_id) for row in identities[str(op_id)]["tensors"]]
        s=pack_one(name,ir["nodes"][op_id],label,cfg,arrays(),actual,recipe)
        t=perf_counter_ns()
        s["prediction"]=schedule(s,1)
        s["analytical_evaluator_host_ns"]=perf_counter_ns()-t
        s["prior_instant_reassignment"]=schedule(s,0)
        cases[name]=s
    n=sum(x["bytes"] for s in cases.values() for x in s["prediction"])
    assert n<=PLAN["budget"]["npu"]["max_local_payload_B"]
    old=NPU/"rtl/tb_local_dma.sv"
    source=old.read_text()
    part=source[source.index("    wire [3:0] axi_awid;"):source.index("    function integer valid_bytes")]
    part=part.replace("ADDR_WIDTH(20)","ADDR_WIDTH(AXI_ADDR)")
    part=part.replace(".s_axis_read_desc_addr(20'd0)",".s_axis_read_desc_addr(desc_addr)")
    part=part.replace(".s_axis_write_desc_addr(20'd0)",".s_axis_write_desc_addr(desc_addr)")
    with DUT.open("x") as file:
        file.write((RUN/"rtl/tb_shared_path.sv").read_text().replace("    DUT_WIRING",part))
    bound=[RUN/"rtl/tb_shared_path.sv",RUN/"rtl/shared_owner.sv",DUT,old,SOURCE/"identity.json",
           NPU/"derived/RTL_SERVICE_ERRORS.csv",Path(__file__).resolve(),
           *sorted(AXI.glob("*.v"))]
    for case in cases:
        bound.extend(WORK/f"{case}.{suffix}" for suffix in ("memh","txt"))
    write(FORECAST,{"pins":pins(bound),"cases":cases,"true_payload_B":n,
        "status_release_guard_cycles":1,"fixture":"Declared one-owner RTL path. Four disjoint 32 B interleaved banks per Tile, phase-separated compute and transfer. Real tensors in memory, array completion via the prior matching RTL boundary."})
    print("Sealed",len(cases),"genuine paired recipes",n,"payload bytes",flush=True)

def compile_rtl():
    assert_budget("build_shared_rtl",PLAN["budget"]["npu"]["RTL_builds_max"])
    verify(read(FORECAST)["pins"])
    argv=[IVERILOG,"-B",MODULES,"-g2012","-s","tb_shared_path","-o",WORK/"shared_path.vvp",
          RUN/"rtl/shared_owner.sv",DUT,*sorted(AXI.glob("*.v"))]
    print([str(x) for x in argv],flush=True)
    subprocess.run(list(map(str,argv)),check=True)

def launch(case):
    assert case in LABELS
    assert_budget("rtl_shared_",PLAN["budget"]["npu"]["RTL_simulation_starts_max"])
    verify(read(FORECAST)["pins"])
    t=perf_counter_ns()
    proc=subprocess.run([str(VVP),"-M",str(MODULES),str(WORK/"shared_path.vvp"),
              f'+cases={WORK/(case+".txt")}',f'+payload={WORK/(case+".memh")}'],check=False)
    print("RTL simulator subprocess wall ns",perf_counter_ns()-t,flush=True)
    proc.check_returncode()

def result():
    seal=read(FORECAST)
    verify(seal["pins"])
    names=("block","tile","write","bytes","ready","accept","complete","beats","bursts")
    metrics={}
    details=[]
    for name,case in seal["cases"].items():
        matching=[t["id"] for t in history() if t["event"]=="finish" and t["id"].startswith("rtl_shared_"+name) and t["exit_code"]==0]
        assert len(matching)==1,(name,matching)
        source=RAW/"P5"/(matching[0]+".log")
        lines=source.read_text().splitlines()
        rtl=[dict(zip(names,map(int,row.split()[1:]))) for row in lines if row.startswith("D ")]
        actual_done,=[int(row.split()[1]) for row in lines if row.startswith("COMPLETE ")]
        pred=case["prediction"]
        assert len(rtl)==len(pred)==2*len(case["geometry"])
        assert actual_done==max(row["complete"] for row in rtl)
        same_order=[(r["block"],r["write"]) for r in rtl]==[(p["block"],p["write"]) for p in pred]
        by={ (r["block"],r["write"]):r for r in rtl}
        absolute_wait_error=[]
        for p in pred:
            r=by[(p["block"],p["write"])]
            assert all(p[k]==r[k] for k in ("bytes","beats","bursts","tile"))
            pw=p["accept"]-p["ready"]
            rw=r["accept"]-r["ready"]
            absolute_wait_error.append(abs(pw-rw))
            details.append({"case":name,"block":p["block"],"tile":p["tile"],"write":p["write"],
              "bytes":p["bytes"],"analytic_ready":p["ready"],"rtl_ready":r["ready"],
              "analytic_start":p["accept"],"rtl_start":r["accept"],"analytic_complete":p["complete"],
              "rtl_complete":r["complete"],"analytic_wait":pw,"rtl_wait":rw})
        suggested=pred[-1]["complete"]
        error=100*abs(suggested/actual_done-1)
        metrics[name]={"events":len(rtl),"actual_span_cycles":actual_done,"predicted_span_cycles":suggested,
             "old_instant_reassignment_cycles":case["prior_instant_reassignment"][-1]["complete"],
             "span_abs_error_pct":error,"fifo_order_match":same_order,"max_wait_error_cycles":max(absolute_wait_error),
             "total_real_wait_cycles":sum(r["accept"]-r["ready"] for r in rtl),
             "defined_ready_boundaries_matched":all(r["accept"]>=r["ready"] for r in rtl),
             "verified_payload":True,"raw_trace":rel(source),
             "pass":error<=5 and same_order and max(absolute_wait_error)==0}
    write_rows(OUT/"NPU_SHARED_EVENTS.csv",details)
    write(OUT/"NPU_SHARED_ADMISSION.json",{"admitted":all(r["pass"] for r in metrics.values()),
       "cycles_includes_notional_array_wait":True,"real_byte_identity_verified":True,"cases":metrics,
       "scope":seal["fixture"],"target_design_assumptions":"Nominal clocks and architectural staging, no PPA or full chiplet timing."})
    print("NPU",[(x,r["actual_span_cycles"],r["span_abs_error_pct"],r["pass"]) for x,r in metrics.items()],flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("prepare","build","launch","score"))
    p.add_argument("case",nargs="?")
    a=p.parse_args()
    if a.action=="launch":
        launch(a.case)
    else:
        {"prepare":prepare,"build":compile_rtl,"score":result}[a.action]()
