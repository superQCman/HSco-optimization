"""Preserve the forecast while adapting testbench expressions to the installed Icarus."""
import difflib
import re
import resource
import subprocess

from npu_fixture import *

def main():
    assert_budget("build_shared_rtl",PLAN["budget"]["npu"]["RTL_builds_max"])
    verify(read(FORECAST)["pins"])
    old=DUT.read_text()
    body=old.replace("reg [255:0] bank[0:1][0:3][0:5119];","reg [255:0] bank[0:40959];")
    for before,after in [
        ("bank[owner][pos%4][pos/4]","bank[owner*20480+(pos%4)*5120+pos/4]"),
        ("bank[t][i%4][i/4]","bank[t*20480+(i%4)*5120+i/4]"),
    ]:
        assert before in body
        body=body.replace(before,after)
    # Older Icarus crashes when continuous nets narrow an expression reading
    # an integer RAM word. Procedural combinational assignments use the same
    # signal equations and settle before the clock edge.
    names=("ready0","ready1","direction","desc_addr","byte_len","tag","is_write",
           "active_len","active_tag","tx_keep","tx_last","pos","tx","stream_bytes")
    for name in names:
        pattern=r"(?m)^    wire( \[[^\n\]]+\])? "+name+r"=([^;\n]*);$"
        def expand(match):
            ty,expr=match.groups()
            return f"    reg{ty or ''} {name};\n    always @* {name} = {expr};"
        body,count=re.subn(pattern,expand,body)
        assert count==1,name
    p=WORK/"tb_shared_path_compat.sv"
    with p.open("x") as f:
        f.write(body)
    with (OUT/"RTL_SYNTAX_COMPAT.diff").open("x") as f:
        f.writelines(difflib.unified_diff(old.splitlines(True),body.splitlines(True),
                                       fromfile=rel(DUT),tofile=rel(p)))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    args=[IVERILOG,"-B",MODULES,"-g2012","-s","tb_shared_path","-o",WORK/"shared_path.vvp",
          RUN/"rtl/shared_owner.sv",p,*sorted(AXI.glob("*.v"))]
    print([str(x) for x in args],flush=True)
    subprocess.run(list(map(str,args)),check=True)
    write(OUT/"RTL_BUILD_COMPATIBILITY.json",{"original_forecast_sha256":sha(FORECAST),
        "portability_only":True,"pins":pins([p,OUT/"RTL_SYNTAX_COMPAT.diff",
                  WORK/"shared_path.vvp",RUN/"rtl/shared_owner.sv"]),
        "reason":"Pinned Icarus internal expression width assertion. Rewrite RAM indexing/combinational testbench expressions at width, using the same frozen equations and payloads."})
if __name__=="__main__":
    main()
