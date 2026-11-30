"""Lower held-out Walker work and reject blind mechanism extrapolation before replay."""
import sys
from collections import Counter

from base import *
sys.path.insert(0,str(P3/"model_snapshot"))
from mapping import classify, digest, gemm, block_bytes, blocks
from cpu_cost import cpu_work, CYCLES_PER_UNIT

NEW_IR=RUN/"workloads/tdmpc2_adarep/logical_ir.json"
SOURCE=RAW/"P2/walker_119"
OUTFILE=OUT/"WALKER119_RECIPES.json"

def get_key(spec):
    return (spec.batch,spec.m,spec.n,spec.k,int(spec.bias))

def work(recipe,field):
    return sum(b[field] for b in recipe)

def lower(hw,policy,ir,steps):
    assert classify(hw,policy)[0]=="valid"
    common=[0]*len(steps)
    recipes={}
    constraints={}
    sequence=[]
    # The old event engine admits one logical op at a time. Only CPU-only
    # compute and the original CPU-side DRAM proxy are common cancellation terms.
    hz=36000000000
    unit_cpu=hz//hw["cpu_hz"]
    unit_mem=hz//hw["dram_hz"]
    def legacy_cpu_dram(n):
        return 0 if not n else unit_mem*(hw["dram_setup_cycles"]+
                                    (n+hw["dram_bytes_per_cycle"]-1)//hw["dram_bytes_per_cycle"])
    for node in ir["nodes"]:
        name=node["name"]
        step=node["logical_step"]
        if name=="branch_visible":
            common[step]+=(hw["cpu_setup_cycles"]+hw["cpu_dispatch_cycles"])*unit_cpu
        if not name.startswith("aten."):
            continue
        args=[(v["shape"],v["dtype"]) for v in node["inputs"]]
        spec=gemm(name,args,node["scalars"])
        if not spec:
            family,units,rb,wb=cpu_work(node)
            if family=="metadata":
                common[step]+=hw["cpu_view_cycles"]*unit_cpu
            else:
                common[step]+=(hw["cpu_setup_cycles"]+units*CYCLES_PER_UNIT[family])*unit_cpu
                common[step]+=legacy_cpu_dram(rb)+legacy_cpu_dram(wb)
            continue
        common[step]+=hw["cpu_dispatch_cycles"]*unit_cpu
        shape=get_key(spec)
        sig=constraints.get(shape)
        if sig is None:
            geom=[]
            for i,(_b,m0,m1,n0,n1) in enumerate(blocks(spec,hw,policy)):
                m,n,k=m1-m0,n1-n0,spec.k
                act,weight,bias,acc=block_bytes(m,n,k,spec.bias)
                r=act+weight+bias
                w=acc
                assert r+w<=hw["npu_sram_bytes_per_tile"]
                geom.append({"tile":i%2,"shape":[m,n,k,int(spec.bias)],"read_B":r,"write_B":w})
            assert sum(b["shape"][0]*b["shape"][1]*b["shape"][2] for b in geom)==spec.macs
            sig=digest(geom)
            recipes[sig]=geom
            constraints[shape]=sig
        sequence.append({"op":node["event_id"],"step":step,"recipe":sig})
    counter=Counter(r["recipe"] for r in sequence)
    data={"classes":recipes,"sequence":sequence}
    data["work"]={"macs":sum(counter[k]*sum(b["shape"][0]*b["shape"][1]*b["shape"][2] for b in rec)
                           for k,rec in recipes.items()),
                  "blocks":sum(counter[k]*len(rec) for k,rec in recipes.items()),
                  "read_B":sum(counter[k]*work(rec,"read_B") for k,rec in recipes.items()),
                  "write_B":sum(counter[k]*work(rec,"write_B") for k,rec in recipes.items())}
    return data,common

def main():
    verify(read(OUT/"NEW_WALKER_IR_SEAL.json")["pins"])
    assert not started("compare_walker_windows")
    ir=read(NEW_IR)
    trace=read(SOURCE/"trace.json")["steps"]
    assert len(trace)==len(ir["semantics"])==32
    eq=read(SOURCE/"equivalence.json")
    data={}
    shares={}
    for label in ("A","B"):
        config=read(CONF/f"effective_{label}.json")
        assert digest(config["effective"])==eq[label]["effective_config_hash"]==config["effective_config_hash"]
        assert config["effective"]["scenario"]==ir["metadata"]["scenario"]
        setup=config["effective"]
        data[label],shares[label]=lower(setup["hardware"],setup["policy"],ir,trace)
        a=data[label]
        assert a["work"]["blocks"]==eq[label]["macro_block_count"] and len(a["sequence"])==eq[label]["gemm_comparisons"]
        a["effective_config_hash"]=config["effective_config_hash"]
    assert shares["A"]==shares["B"]
    assert len(shares["A"])==32 and all(x>=0 for x in shares["A"])
    assert data["A"]["work"]["macs"]==data["B"]["work"]["macs"]
    assert [j["op"] for j in data["A"]["sequence"]]==[j["op"] for j in data["B"]["sequence"]]
    # Preselect fresh stateful stock-DDR cases using structural work only,
    # spending capacity on the most repeated high-traffic recipe pairs.
    limit=read(LOCK)["budget"]["window"]["stock_RAM_requests_64B_max"]
    pair_stats=Counter((a["recipe"],b["recipe"]) for a,b in zip(data["A"]["sequence"],data["B"]["sequence"]))
    all_cases={k:v for t in data.values() for k,v in t["classes"].items()}
    req_count={k:sum((b[d]+63)//64 for b in g for d in ("read_B","write_B")) for k,g in all_cases.items()}
    direct=[]
    spending=0
    for pair,multiplicity in sorted(pair_stats.items(),key=lambda p:(-p[1]*sum(req_count[k] for k in p[0]),p[0])):
        added=[k for k in dict.fromkeys(pair) if k not in direct]
        extra=sum(req_count[k] for k in added)
        if extra and spending+extra<=limit:
            direct.extend(added)
            spending+=extra
    assert spending and len(direct)>0
    write(OUTFILE,{"tracks":data,"cpu_common_proxy_ticks":shares["A"],
        "cpu_source_tick_hz":36000000000,"trace_sha256":sha(NEW_IR),
        "target_timing_imported":False,"action_paths":[r["path"] for r in trace],
        "stock_stateful_recipes":direct,"planned_stock_requests_64B":spending,
        "bytes_and_order_matched":True,
        "configuration_pair":"Same CPU and serialized ATen admit, ownership from actual tiling and declared phase separation."})
    print("True new-window operations",len(data["A"]["sequence"]),
          "32 action boundaries; stateful DRAM work sealed",len(direct),spending,flush=True)
if __name__=="__main__":
    main()
