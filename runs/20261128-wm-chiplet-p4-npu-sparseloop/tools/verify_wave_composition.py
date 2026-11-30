"""Verify reusable isolated OS wave units while full-block RTL runs continue."""
import argparse
from collections import Counter
from itertools import product

from common import *
from run_rtl import ART, SCRATCH, VVP, MODULES, Runner
from score_rtl import observations

LOCK = RUN/"configs/WAVE_COMPOSITION_LOCK.json"

def waves(shape):
    m,n,k,_=shape
    return Counter((min(16,m-i),min(16,n-j),k) for i,j in product(range(0,m,16),range(0,n,16)))

def lock():
    trials=read(RUN/"configs/RTL_TRIALS.json")
    held=trials["array"]["holdout"]
    forms=sorted({u for row in held for u in waves(row["shape"])})
    independent={x["id"]:x["shape"] for x in held if x["shape"] in ([24,12,512,1],[1,128,256,1])}
    assert len(independent)==2
    write(LOCK,{"wave_units":{str(550+i):list(u) for i,u in enumerate(forms)},
                "whole_block_controls":independent,
                "tail_bias_control":{"id":592,"mnkb":[7,13,16,1]},
                "rtl_invocations_max":2,"wall_limit":None,
                "scope":"Wave clear resets state, separate no-stall wave issue and output completion, then a single 16-wide in-order bias pass. Use measured independent wave edges and exact counts of valid outputs to compose shape service. Full-block batch runs independently.",
                "frozen_parent":sha(RUN/"configs/RTL_TRIALS.json"),
                "frozen_dma":sha(ART/"FROZEN_DMA_FORECAST.json"),
                "rtl_script_sha256":sha(Path(__file__))})

def run_file(runner,name,image,items):
    source=SCRATCH/f"{name}.txt"
    with source.open("x") as stream:
        stream.write("".join(" ".join(map(str,item))+"\n" for item in items))
    vvp=SCRATCH/"rtl_bin"/(image+".vvp")
    assert sha(vvp)==read(ART/"LOCAL_RTL_BINARIES.json")[image]
    runner.call(name,[VVP,"-M",MODULES,vvp,f"+cases={source}"])

def validate():
    frozen=read(LOCK)
    assert frozen["rtl_script_sha256"]==sha(Path(__file__))
    assert frozen["frozen_parent"]==sha(RUN/"configs/RTL_TRIALS.json")
    assert frozen["frozen_dma"]==sha(ART/"FROZEN_DMA_FORECAST.json")
    r=Runner()
    units={int(i):t for i,t in frozen["wave_units"].items()}
    ctl={int(i):s for i,s in frozen["whole_block_controls"].items()}
    bc=frozen["tail_bias_control"]
    data=[[i,*wave,0,0] for i,wave in units.items()]
    data+=[[i,*shape,0] for i,shape in ctl.items()]
    data.append([bc["id"],*bc["mnkb"],0])
    # DMA is independent and admits directly watched per-request reference.
    dma=r.trials["dma"]["holdout"]
    run_file(r,"dma_holdout_parallel","dma",
             [[x["id"],int(x["kind"]=="dma_write"),x["bytes"],0,0] for x in dma])
    run_file(r,"array_wave_composition","array_token",data)
    obs=observations("array","wave_composition")
    raw={}
    for i,u in units.items():
        row=obs[i]
        m,n,k=u
        assert row["waves"]==1 and row["outputs"]==m*n and row["macs"]==m*n*k and row["bias_cycles"]==0
        assert row["stall_cycles"]==0
        raw[tuple(u)]=row
    bias=bias_quantum(bc,obs[bc["id"]])
    estimates={}
    for item in r.trials["array"]["holdout"]:
        terms=waves(item["shape"])
        a,b,k,has_bias=item["shape"]
        macs=sum(raw[key]["macs"]*count for key,count in terms.items())
        outs=sum(raw[key]["outputs"]*count for key,count in terms.items())
        assert (macs,outs)==(a*b*k,a*b)
        ep=has_bias*((outs+bias-1)//bias)
        cycles=sum(raw[key]["cycles"]*count for key,count in terms.items())+ep
        i=item["id"]
        row={"id":i,"m":a,"n":b,"k":k,"bias":has_bias,"cycles":cycles,
             "bias_cycles":ep,"stall_cycles":0,"macs":macs,"outputs":outs,"waves":sum(terms.values())}
        if i in ctl:
            assert row==obs[i], (row,obs[i])
        estimates[i]=row
    write(ART/"ARRAY_COMPOSED_REFERENCE.json",{
        "array_rows_by_id":estimates,
        "unique_measured_wave_units":len(raw),"independently_simulated_whole_controls":list(ctl),
        "timing_scope":"Exact composition of independent RTL wave edge counts with per-wave clear and a whole-output 16-wide bias pass.",
        "raw_wave_reference_file":"raw/P4/rtl_simulations/array_wave_composition.log",
        "rtl_bias_partial_check":obs[bc["id"]]})
    print("Composed",len(estimates),"cases using",len(raw),"independently measured wave types;",len(ctl),"whole-block controls.")

def bias_quantum(case,record):
    width=16
    a,b,_,do_bias=case["mnkb"]
    assert do_bias and (a*b)%width
    assert record["outputs"]==a*b and record["bias_cycles"]==(a*b+width-1)//width
    return width

def crosscheck():
    measured=observations("array","holdout")
    provisional={int(i):row for i,row in read(ART/"ARRAY_COMPOSED_REFERENCE.json")["array_rows_by_id"].items()}
    assert measured==provisional
    assert observations("dma","holdout_parallel")==observations("dma","holdout")
    write(ART/"DIRECT_AND_COMPOSED_RTL_MATCH.json",{"same_complete_block_cycles_observed":len(measured),
          "same_observed_dma_request_counts":len(observations("dma","holdout")),
          "scope":"Nominal cycles and counts for all frozen service keys are reproduced through independent full-block simulation as well."})
    print("Composed estimates and direct RTL agree on all frozen service keys.")

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("operation",choices=["lock","validate","crosscheck"])
    op=cli.parse_args().operation
    {"lock":lock,"validate":validate,"crosscheck":crosscheck}[op]()

