"""Verify byte identity and rederive each headline without importing the score implementation."""
from continuous_inputs import *
from statistics import mean,median
import csv,struct,math
from prefetch_context import marker,stats_block
def close(a,b):return math.isclose(a,b,rel_tol=1e-11,abs_tol=1e-8)
def archive(path,items):
    for name,entry in items.items():
        stored=path/name;separate=not stored.exists()
        if separate:stored=path/(name+".gz")
        blob=stored.read_bytes()
        assert hashlib.sha256(blob).hexdigest()==entry["archive_sha256"]
        raw=gzip.decompress(blob) if separate else blob
        assert len(raw)==entry["bytes"] and hashlib.sha256(raw).hexdigest()==entry["sha256"]
    return len(items)
def main():
    pred=read(OUT/"predictions.json");times=read(OUT/"primary_only_timing.json");official=read(OUT/"scores.json")
    refs=read(OUT/"o3_references.json");par=read(OUT/"serial_input_parity.json");seal=read(OUT/"prediction_seal.json")
    assert all(digest(ROOT/p)==h for p,h in seal["sha256"].items());a_files=o_files=0
    for n,v in par.items():
        path=RAW/("full_"+n);a_files+=archive(path,read(path/"files.json")["members"])
        assert digest(OUT/(n+".ir.gz"))==v["ir_sha256"]
        with gzip.open(OUT/(n+".ir.gz"),"rb") as f:
            magic,ops,_,__,entry,end,macros=struct.unpack("<4s6I",f.read(28))
            assert magic==b"CWM1" and (ops,entry,end,macros)==tuple(v[k] for k in ("full_uops","entry_marker_index","end_marker_index","body_macros"))
    errors={};cycle_errors={};nroi=0;oncore=[];pcis=[]
    for k,v in refs.items():
        path=RAW/v["job"];o_files+=archive(path,read(path/"files.json"))
        cfg=config_dict(gzip.decompress((path/"config.ini.gz").read_bytes()).decode());mk=marker(path.with_suffix(".log"))
        span=mk["roi_end_tick"]-mk["roi_begin_tick"];stats=stats_block(gzip.decompress((path/"stats.txt.gz").read_bytes()).decode(),span)
        clock=int(cfg[cfg["system.cpu"]["clk_domain"]]["clock"]);cycles,retired=divmod(span,clock)[0],int(stats["simInsts"])
        assert span==cycles*clock and cycles==int(stats["system.cpu.numCycles"]) and cycles==v["cycles"]
        N=par[k.split("/")[0]]["body_macros"];tim=times["query"][k];p=pred[k]
        assert N+3==retired and close(tim["CPI"],(p["B"]+tim["R"]-tim["H"])/N)
        errors[k]=100*abs(tim["CPI"]-cycles/retired)/(cycles/retired);cycle_errors[k]=100*abs(tim["CPI"]*N-cycles)/cycles
        assert mk["checksum_hex"]==oracle(k.split("/")[0])
        pcis.append(v["pc_and_stores_matched"]);oncore.append(mk["roi_host_ns"]);nroi+=cycles
    groups={"all_new":list(refs),**{g:[k for k in refs if k.split("/")[0] in prog] for g,prog in PLAN["holdout"]["buckets"].items()}}
    result={g:mean(errors[k] for k in keys) for g,keys in groups.items()};alt={g:mean(cycle_errors[k] for k in keys) for g,keys in groups.items()}
    assert all(close(v,official["summary"][g]["MAPE_pct"]["primary"]) and close(alt[g],official["same_denominator_MAPE_pct"][g]) for g,v in result.items())
    assert set(pred)=={r["key"] for r in csv.DictReader((OUT/"all_point_errors.csv").open())}
    led=list(csv.DictReader((RUN/"cost_ledger.csv").open()))
    proc=sum(float(v["wall_time_s"]) for v in led if v["id"].startswith("align_"))
    head=times["query"].values()
    cost={"total_primary_one_preparation_per_program_and_cache_s":times["sum_inclusive_shared_ns"]/1e9,
        "total_head_with_tables_and_fresh_schedule_process_s":sum(v["compute_after_prep_ns"] for v in head)/1e9,
        "median_head_from_prepared_tables_ms":median(v["compute_after_prep_ns"] for v in head)/1e6,
        "median_inclusive_single_query_ms":median(v["inclusive_single_cold_query_ns"] for v in head)/1e6,
        "event_schedule_component_only_s":sum(v["R_and_H_core_ns"] for v in head)/1e9,
        "gem5_instrumented_roi_s":sum(oncore)/1e9,"gem5_instrumented_processes_wall_s":proc,"trace_collection_excluded_from_primary":True}
    ev=events();o3=[i for i,e in enumerate(ev) if e["event"]=="start" and e["id"].startswith("align_")]
    si=next(i for i,e in enumerate(ev) if e["id"]=="supply_prediction_seal" and e.get("exit_code")==0)
    assert len(o3)==16 and min(o3)>si and [si,min(o3)]==official["holdout_seal_finish_then_first_O3_indices"]
    write(OUT/"verified_from_raw.json",{"model_seal_verified":True,"seal_before_every_new_O3":True,"new_ref_cases":len(refs),"whole_trace_inputs":len(par),
        "all_untimed_uops":sum(v["full_uops"] for v in par.values()),"archive_members_validated":{"untimed":a_files,"detailed":o_files},
        "gem5_cycles_recounted":nroi,"matched_body_PC_and_store_flags":sum(pcis),"independent_MAPE_pct":result,"same_denominator_MAPE_pct":alt,
        "timing":cost,"checked_by_primary_only_replay":times["qualified_identical"],"all_new_fits":0,"source":"raw archive SHA and decompressed byte count, region markers, effective clock and raw retired instructions. Alternate primary implementation recomputed all 16 B,R,H."})
    print(result,alt,cost,a_files,o_files)
if __name__=="__main__":main()

