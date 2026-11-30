"""Postscore diagnosis of the added 24-row work and a neighboring capacity discontinuity."""
from collections import Counter
from itertools import product
from ctx import *
def diagnose():
    qgrid=read(OUT/"ROW_LABELS.json")["cycles"]["24"]
    label=lambda q:qgrid[str(q)]
    w=(1/24-1/25)/(1/23-1/25); midpoint=w*label(23)+(1-w)*label(25)
    pct=lambda l,r:100*(l-r)/max(l,r)
    ch=lambda n:"tie" if abs(n)<=1 else ("larger_faster" if n>0 else "smaller_faster")
    inside=[pct(label(16),label(v)) for v in (23,25)]
    prior=read(OUT/"FORECAST_SEAL.json")["predictions"];allrows=list(csv.DictReader((OUT/"POINTS.csv").open()))
    cases={r["case"] for r in allrows if r["family"]=="ln_mid"};raw={(r["case"],int(r["sq"])):int(r["gem5"]) for r in allrows}
    sample=[]
    for i in sorted(cases):
        v=pct(raw[i,16],raw[i,24]);guess=pct(prior[i]["16"]["fused"],prior[i]["24"]["fused"])
        sample.append(dict(case=i,q16=raw[i,16],q24=raw[i,24],measured_pct=v,forecast_pct=guess,measured_class=ch(v),forecast_class=ch(guess)))
    stats_keys=["simInsts","system.cpu.commitStats0.numLoadInsts","system.cpu.commitStats0.numStoreInsts","system.cpu.iew.lsqFullEvents","system.cpu.rename.SQFullEvents","system.cpu.dcache.demandMisses::total","system.l2.demandMisses::total","system.cpu.lsq0.blockedByCache","system.cpu.lsq0.rescheduledLoads"]
    collected={}
    for q in (16,23,25,32,47,49):
        d=RAW/f"factorial/n24/sq{q}"; pairs=[l.split()[:2] for l in (d/"stats.txt").read_text().splitlines()]
        have={p[0]:int(p[1]) for p in pairs if len(p)==2 and p[0] in stats_keys}
        assert set(have)==set(stats_keys)
        collected[q]={"roi_cycles":label(q),"whole_guest_counters":have}
    return {"registered_labels_24row_development":{q:label(q) for q in (16,23,25,32,47,49)},
        "inverse24_estimate":midpoint,"neighbor_spread_pct":abs(pct(label(23),label(25))),"predicted_gain_16_to_24_pct":pct(label(16),midpoint),"possible_signed_effects_at_two_neighbor_labels_pct":inside,
        "heldout_errors_16_24":sum(s["measured_class"]!=s["forecast_class"] for s in sample),"heldout_count":len(sample),
        "min_actual_effect_pct":min(s["measured_pct"] for s in sample),"max_actual_effect_pct":max(s["measured_pct"] for s in sample),
        "heldout_pairs":sample,"development_stats":collected,
        "interpretation":"Retrospective, after scoring. Neighbor values span several direction labels; endpoints are not physical bounds on the missing capacity. Whole-guest counters include warm-up and output outside the two timed invocations. They establish different queue pressure at fixed committed work, but cannot assign individual ROI cycles to any counter or prove the exact cause. No new architectural runs."}

