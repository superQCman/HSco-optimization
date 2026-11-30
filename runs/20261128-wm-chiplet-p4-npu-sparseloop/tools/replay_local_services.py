"""Replay qualified physical candidates with validated local service mechanisms."""
import argparse
from collections import Counter
import gzip
import os
import sys

from common import *
from freeze_rtl_trials import array_structural
from score_rtl import predicted_dma

sys.path.insert(0, str(RUN / "model_snapshot"))
from evaluate import evaluate
from mapping import digest

ART = RUN / "derived"
SERVICE = ART / "SERVICE_ADMISSION.json"
LOCK = RUN / "configs/REPLAY_BUDGET_LOCK.json"

class MatchedService:
    def __init__(self, source, hw):
        self.admission = read(source)
        self.source_sha = sha(source)
        self.counts = Counter()
        self.missing = Counter()
        self.scope = {
            "npu_array_rows":16,"npu_array_cols":16,"npu_dtype":"float32","accumulator_dtype":"float32",
            "npu_hz":900000000,"dma_hz":600000000,"dma_bytes_per_cycle":32,
        }
        assert all(hw[k]==v for k,v in self.scope.items())
        assert self.admission["status"] == "partial_verified_reference_design"

    def cost(self, kind, key, derived, old):
        selected = self.admission["support"][kind].get(key)
        if selected is None:
            self.counts[f"{kind}_legacy"] += 1
            self.missing[f"{kind}:{key}"] += 1
            return old
        assert derived==selected["predicted_cycles"] and selected["absolute_pct_error"] <= self.admission["limit_pct"]
        self.counts[f"{kind}_updated"] += 1
        return derived

    def compute(self, m, n, k, bias, old):
        shape = (m,n,k,bias)
        return self.cost("compute", ",".join(map(str,shape)), array_structural(shape), old)

    def dma(self, kind, length, old):
        terms = self.admission["dma_terms"][kind]
        return self.cost("dma", f"{kind}:{length}", predicted_dma(terms,length), old)

    def provenance(self, config_hash):
        return {
            "local_service_reference": relative(SERVICE),
            "local_service_sha256": self.source_sha,
            "timing_effective_config_hash": digest({"base": config_hash, "local_service_sha256":self.source_sha,
                                                    "encoder_sha256":sha(RUN/"model_snapshot/evaluate.py")}),
            "service_use_counts": dict(self.counts),
            "unsupported_local_service_keys": dict(self.missing),
            "score_status": "Conditional replay with matched local nominal cycles; system latency uncalibrated.",
        }

def lock():
    admitted = read(SERVICE)
    assert admitted["support"]["compute"]["1,128,24,1"]["case_id"]==85
    assert admitted["support"]["dma"]["dma_read:12896"]["case_id"]==84
    assert admitted["support"]["dma"]["dma_write:512"]["case_id"]==86
    assert read(ART/"REAL_NUMERICAL_MATCH.json")["status"]=="pass"
    pins = [SERVICE, ART/"FROZEN_DMA_FORECAST.json", ART/"RTL_SERVICE_ERRORS.csv",
            RUN/"tools/score_rtl.py", RUN/"tools/freeze_rtl_trials.py", RUN/"tools/replay_local_services.py",
            *sorted((RUN/"model_snapshot").glob("*.py"))]
    for name in ("A","B"):
        p = P3/"configs"/f"request_{name}.json"
        pins.append(p)
        request = read(p)
        pins.extend(ROOT/request[k] for k in ("config","logical_ir","equivalence"))
    write(LOCK, {"cases":["A","B"],"maximum_replay_jobs":2,"wall_limit":None,
                "retained_bytes":268435456,"scratch_bytes":1073741824,
                "pin_sha256":{relative(p):sha(p) for p in dict.fromkeys(pins)},
                "replace_only":"Compute and local DMA service durations for keys admitted by fixed local RTL check. Same qualified IR, legal mapping and op ordering. Use original scheduler to recompute release, overlap and contention.",
                "pair_claim":"Conditional ordering at frozen P3 target frequencies, CPU and remote memory parameters. Complete target accuracy awaits independent full-window reference."})

def replay(name):
    budget = read(LOCK)
    for p,s in budget["pin_sha256"].items():
        assert sha(ROOT/p)==s,p
    assert name in budget["cases"]
    assert len(list(ART.glob("replay_[AB]/evaluation_result.json"))) < budget["maximum_replay_jobs"]
    request = read(P3/"configs"/f"request_{name}.json")
    request["output"] = str(ART/f"replay_{name}")
    hw = read(ROOT/request["config"])["effective"]["hardware"]
    local = MatchedService(SERVICE,hw)
    os.chdir(ROOT)
    result = evaluate(request,local)
    assert result["result_status"]=="approximate"
    print(name,result["metrics"]["target_latency_s"],local.counts,local.missing,flush=True)

def first_events(path, last=99):
    result={}
    with gzip.open(path,"rt") as stream:
        for line in stream:
            value=json.loads(line)
            if value["id"] in (84,85,86,94):
                result[value["id"]]=value
            if value["id"]>last+20:
                break
    assert len(result)==4,path
    return result

def pair():
    data={}
    for name in ("A","B"):
        a=read(P3/f"derived/candidate_{name}/evaluation_result.json")
        b=read(ART/f"replay_{name}/evaluation_result.json")
        for key in ("scenario_id","policy_id","input_hash","logical_ir_file_sha256",
                    "hardware_hash","effective_config_hash","quality"):
            assert a[key]==b[key],key
        old=a["conditional_event_replay"]
        new=b["conditional_event_replay"]
        for key in ("counts_by_kind","operator_counts","traffic_and_work","final_bytes_by_pool","tick_hz"):
            assert old[key]==new[key],key
        counts=b["provenance"]["service_use_counts"]
        assert counts.get("compute_updated",0)+counts.get("compute_legacy",0)==old["counts_by_kind"]["npu_compute"]
        assert counts.get("dma_updated",0)+counts.get("dma_legacy",0)==old["counts_by_kind"]["dma_read"]+old["counts_by_kind"]["dma_write"]
        data[name]={"sram_KiB":read(P3/f"configs/effective_{name}.json")["effective"]["hardware"]["npu_sram_bytes_per_tile"]//1024,
                    "old_ms":a["metrics"]["target_latency_s"]*1000, "new_ms":b["metrics"]["target_latency_s"]*1000,
                    "conditional_status":b["calibration_status"],"services":counts,
                    "unsupported_local_service_keys":b["provenance"]["unsupported_local_service_keys"],
                    "timing_hash":b["provenance"]["timing_effective_config_hash"],"mapping_hash":b["effective_config_hash"],
                    "peak_SRAM_B":{p:n for p,n in new["peak_bytes_by_pool"].items() if p.startswith("sram.")},
                    "macs":new["traffic_and_work"]["npu_macs"],
                    "D2D_payload_B":new["traffic_and_work"]["d2d_message_payload_bytes"],
                    "D2D_wire_B":new["traffic_and_work"]["d2d_wire_bytes"],
                    "dma_read_B":new["traffic_and_work"]["dma_read_payload_bytes"],
                    "dma_write_B":new["traffic_and_work"]["dma_write_payload_bytes"],
                    "GEMM_blocks":new["traffic_and_work"]["gemm_blocks"]}
    a,b=data["A"],data["B"]
    raw_a=first_events(P3/"derived/candidate_A/physical_events.jsonl.gz")
    new_a=first_events(ART/"replay_A/physical_events.jsonl.gz")
    for k in (84,85,86,94):
        for field in ("kind","block","resource","deps"):
            assert raw_a[k][field]==new_a[k][field]
    assert a["macs"]==b["macs"]
    indices={key: sorted(data,key=lambda n:data[n][key]) for key in ("old_ms","new_ms")}
    tick_hz=read(ART/"replay_A/evaluation_result.json")["conditional_event_replay"]["tick_hz"]
    write(ART/"AB_RERANK.json",{
        "candidates":data, "ranking":indices,
        "percent_B_faster_old":100*(1-b["old_ms"]/a["old_ms"]),
        "percent_B_faster_new":100*(1-b["new_ms"]/a["new_ms"]),
        "absolute_new_margin_ms":a["new_ms"]-b["new_ms"],
        "real_event_A":{"original":raw_a,"rerun":new_a,"tick_hz":tick_hz,
                        "old_DMA86_queue_ns":(raw_a[86]["start"]-raw_a[86]["ready"])*1e9/tick_hz,
                        "new_DMA86_queue_ns":(new_a[86]["start"]-new_a[86]["ready"])*1e9/tick_hz},
        "claims":{"domain":"same 32-step qualified Walker prefix, ideal local RTL service contracts and P3's remaining assumed queues/frequencies",
                  "target_timing":"uncalibrated","full_paired_order_error":None,"ppa":None}})
    print(indices, {k:v["new_ms"] for k,v in data.items()},flush=True)

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("cmd",choices=["lock","A","B","pair"])
    args=cli.parse_args()
    if args.cmd in ("A","B"):
        replay(args.cmd)
    elif args.cmd=="lock":
        lock()
    else:
        pair()

if __name__=="__main__":
    main()

