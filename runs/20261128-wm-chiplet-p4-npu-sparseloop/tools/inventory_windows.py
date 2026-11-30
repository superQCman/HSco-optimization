"""Enumerate real replay service inputs, never importing prior timing as reference."""
from collections import Counter
import gzip
from common import P3, BASE, RUN, read, sha, write

def collect(profile):
    events = P3 / f"derived/candidate_{profile}/physical_events.jsonl.gz"
    shapes = Counter()
    lengths = Counter()
    paired = {}
    prev_reads = {}
    import json
    with gzip.open(events, "rt") as stream:
        for line in stream:
            row = json.loads(line)
            kind = row["kind"]
            if kind == "dram_read" and "block" in row and "operand_bytes" in row:
                prev_reads[(row["op"], tuple(row["block"]))] = row["operand_bytes"][2] > 0
            elif kind == "npu_compute":
                _, m0, m1, n0, n1, k = row["block"]
                bias = prev_reads.pop((row["op"], tuple(row["block"])))
                shapes[(m1-m0, n1-n0, k, int(bias))] += 1
            elif kind in {"dma_read", "dma_write"}:
                lengths[(kind, row["payload_bytes"])] += 1
            if profile == "A" and 82 <= row["id"] <= 99:
                paired[row["id"]] = row
    assert not prev_reads
    return {"event_stream": str(events.relative_to(RUN.parents[1])), "event_stream_sha256": sha(events),
            "compute_cases": [{"mnkb": list(k), "count": n} for k, n in sorted(shapes.items())],
            "dma_cases": [{"kind": k, "bytes": b, "count": n} for (k,b), n in sorted(lengths.items())],
            "paired_events": paired}

def main():
    payload = {k: collect(k) for k in ("A", "B")}
    record = read(BASE / "configs/REAL_FRAGMENTS.json")["npu"]
    for item in record["events_from_p3"]:
        if 82 <= item["id"] <= 88:
            archived = payload["A"]["paired_events"][item["id"]]
            assert (item["id"], item["cycles"], item["block"], item["kind"]) == (
                archived["id"], archived["cycles"], archived["block"], archived["kind"])
    write(RUN / "derived/REAL_SERVICE_INVENTORY.json", payload)
    print({k: (len(v["compute_cases"]), len(v["dma_cases"])) for k,v in payload.items()})

if __name__ == "__main__":
    main()

