"""Attribute the local-to-window timing change from existing event summaries."""
from common import P3, RUN, read, write

def main():
    out=RUN/"derived"
    right=read(out/"AB_RERANK.json")
    delta={}
    for name in ("A","B"):
        before=read(P3/f"derived/candidate_{name}/evaluation_result.json")["conditional_event_replay"]
        after=read(out/f"replay_{name}/evaluation_result.json")["conditional_event_replay"]
        hz=after["tick_hz"]
        detail={}
        for field in ("busy_ticks_by_resource","queue_ticks_by_resource"):
            detail[field.replace("_ticks","_ms_delta")] = {
                k:(after[field].get(k,0)-before[field].get(k,0))*1000/hz
                for k in sorted(before[field].keys()|after[field].keys())
            }
        detail["whole_window_delta_ms"]=right["candidates"][name]["new_ms"]-right["candidates"][name]["old_ms"]
        delta[name]=detail
    full=right["real_event_A"]
    ns=1e9/full["tick_hz"]
    span={}
    for method in ("original","rerun"):
        events=full[method]
        local=sum(events[str(k)]["finish"]-events[str(k)]["start"] for k in (84,85,86))
        exposed=events["86"]["finish"]-events["84"]["start"]
        wait=exposed-local
        assert wait>=0
        span[method]={"service_ns":local*ns,"wait_ns":wait*ns,"elapsed_ns":exposed*ns}
    write(out/"AB_SERVICE_BREAKDOWN.json",{
        "candidate_A_excerpt":span,"whole_window":delta,
        "scope":"Resource service and queued time sums; actual elapsed time includes overlap. Competing local DMA event 94 drives queue in the excerpt. Conditional event model only."
    })
    print(span,delta)

if __name__=="__main__":
    main()

