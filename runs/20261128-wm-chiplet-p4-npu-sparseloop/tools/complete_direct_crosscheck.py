"""Complete only the one full-block case missing from the buffered RTL run."""
import sys

from common import *
from run_rtl import Runner
from score_rtl import observations
from verify_wave_composition import run_file

LOCK=RUN/"configs/FINAL_DIRECT_BLOCK_LOCK.json"

def lock():
    outcomes=observations("array","holdout")
    plan=read(RUN/"configs/RTL_TRIALS.json")["array"]["holdout"]
    pending=[p for p in plan if p["id"] not in outcomes]
    assert len(outcomes)==18 and len(pending)==1
    assert pending[0]["shape"]==[128,128,518,1]
    combined=read(RUN/"derived/ARRAY_COMPOSED_REFERENCE.json")["array_rows_by_id"]
    assert all(row==combined[str(i)] for i,row in outcomes.items())
    assert observations("dma","holdout")==observations("dma","holdout_parallel")
    budget=read(RUN/"configs/FRAGMENT_BUDGET_LOCK.json")["resources"]
    launches=len(list((RAW/"rtl_simulations").glob("*.launch.json")))
    assert launches+1<=budget["separate_rtl_invocations_max"]
    write(LOCK,{"maximum_launches":1,"existing_invocation_cap":budget["separate_rtl_invocations_max"],
                "case":pending[0],"no_new_fitting":True,"wall_limit":None,
                "prior_direct_sha256":sha(RAW/"rtl_simulations/array_holdout.log"),
                "prior_prediction_sha256":sha(RUN/"derived/ARRAY_COMPOSED_REFERENCE.json")})
    print("18 complete directly observed blocks match. One remaining block",pending[0]["shape"])

def run_last():
    case=read(LOCK)["case"]
    run_file(Runner(),"array_direct_last","array_token",[[case["id"],*case["shape"],0]])

def check():
    proven=read(LOCK)
    assert proven["prior_direct_sha256"]==sha(RAW/"rtl_simulations/array_holdout.log")
    assert proven["prior_prediction_sha256"]==sha(RUN/"derived/ARRAY_COMPOSED_REFERENCE.json")
    observed=observations("array","holdout")
    final=observations("array","direct_last")
    assert set(final)=={proven["case"]["id"]} and not (final.keys()&observed.keys())
    observed.update(final)
    composed={int(k):v for k,v in read(RUN/"derived/ARRAY_COMPOSED_REFERENCE.json")["array_rows_by_id"].items()}
    assert observed==composed and len(observed)==19
    assert observations("dma","holdout")==observations("dma","holdout_parallel")
    write(RUN/"derived/DIRECT_AND_COMPOSED_RTL_MATCH.json",{
        "same_complete_block_cycles_observed":len(observed),
        "same_observed_dma_request_counts":len(observations("dma","holdout")),
        "method":"18 outputs produced before duplicate worker retirement, one exact remaining case re-run under its frozen nominal conditions, with no fitting or ranking changes.",
        "array_logs":["raw/P4/rtl_simulations/array_holdout.log","raw/P4/rtl_simulations/array_direct_last.log"]})
    print("Direct and composed RTL match all 19 complete block timing cases and 26 DMA request classes.")

if __name__=="__main__":
    {"lock":lock,"run":run_last,"check":check}[sys.argv[1]]()

