"""Seal the unchanged hot-write contract before the two reserved SQ references."""
from common import *

def main():
    assert not any(e["id"] in {"o3_joint_24","o3_joint_48"} for e in starts("o3_joint_"))
    d=read(OUT/"CPU_SQ_DEV_OBSERVATIONS.json")
    assert set(d)=={"16","32","64"}
    qualified={}
    for n,p in d.items():
        q=p["timings_cycles"]
        assert q["accept_to_ack_H"]["median"]==2
        assert q["ack_to_next_backlogged_hit_accept"]["median"]==0
        qualified[n]={"read_only_observer_cycles":p["cycles"],
            "write_hit_cycles":2,"already_committed_ack_gap_cycles":0}
    write(OUT/"CPU_CORRECTED_SEAL.json",{"mechanism":"Unchanged two-cycle resident store response and zero already-committed backlogged inter-issue gap. Both are already present in the Concorde formula. No CPU timing replacement admitted from the isolated service.",
          "predictions":{},"unmodified_forecast_sha256":digest(OUT/"CPU_BASE_FORECAST.json"),
          "development_sha256":digest(OUT/"CPU_SQ_DEV_OBSERVATIONS.json"),"development":qualified,
          "basis":"No new fitted coefficient. Keep the old prospective forecast for held-out SQ24 and SQ48."})
    print("Existing resident 2-cycle and backlogged 0-cycle terms–no retuning before SQ24/48.")

if __name__=="__main__":
    main()

