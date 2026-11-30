"""Use the sealed staging address width for the proven AXI path."""
import argparse
import resource

from npu_fixture import *

BINARY=WORK/"shared_routed.vvp"
REV=OUT/"RTL_ROUTE_BINARY.json"

def build():
    assert_budget("build_shared_rtl",PLAN["budget"]["npu"]["RTL_builds_max"])
    verify(read(FORECAST)["pins"])
    verify(read(OUT/"RTL_BUILD_COMPATIBILITY.json")["pins"])
    old=WORK/"tb_shared_path_compat.sv"
    src=old.read_text()
    dest=WORK/"tb_shared_path_routed.sv"
    for name in ("awaddr","araddr"):
        narrower=f"wire [19:0] axi_{name};"
        assert src.count(narrower)==1
        src=src.replace(narrower,f"wire [AXI_ADDR-1:0] axi_{name};")
    src=src.replace(".s_axis_read_desc_id(4'b0)",".s_axis_read_desc_id(8'b0)")
    src=src.replace(".s_axis_write_data_tid(4'b0)",".s_axis_write_data_tid(8'b0)")
    with dest.open("x") as f:
        f.write(src)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    args=[IVERILOG,"-B",MODULES,"-g2012","-s","tb_shared_path","-o",BINARY,
          RUN/"rtl/shared_owner.sv",dest,*sorted(AXI.glob("*.v"))]
    print([str(x) for x in args],flush=True)
    subprocess.run(list(map(str,args)),check=True)
    write(REV,{"original_forecast_sha256":sha(FORECAST),"pins":pins([BINARY,dest]),
        "changes":"Use full declared staging address width for the inherited interconnect nets. No timing changes or target results consulted."})

def run(case):
    assert case in LABELS
    assert_budget("rtl_shared_",PLAN["budget"]["npu"]["RTL_simulation_starts_max"])
    verify(read(FORECAST)["pins"])
    rev=read(REV)
    assert rev["original_forecast_sha256"]==sha(FORECAST)
    verify(rev["pins"])
    t=perf_counter_ns()
    argv=[VVP,"-M",MODULES,BINARY,f'+cases={WORK/(case+".txt")}',f'+payload={WORK/(case+".memh")}']
    print([str(x) for x in argv],flush=True)
    subprocess.run(list(map(str,argv)),check=True)
    print("RTL simulator subprocess wall ns",perf_counter_ns()-t,flush=True)

if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("mode",choices=("build","run"))
    a.add_argument("case",nargs="?")
    p=a.parse_args()
    build() if p.mode=="build" else run(p.case)
