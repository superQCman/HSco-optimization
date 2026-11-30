"""Account for matched store traffic in the P4 development ROIs, without fitting."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from statistics import median
from struct import Struct
from typing import NamedTuple


RUN = Path(__file__).resolve().parents[1]
RAW = RUN / "raw" / "P4"
ROW = Struct("<QQQQIHBB")
CAP = 1_500_000  # ROUND_GATE.json: observer row budget, not a completeness claim
RENAME_FULL = {16: 17793, 32: 17518, 64: 18786}  # CPU_SQ_DEV_OBSERVATIONS.json


class Packet(NamedTuple):
    when: tuple  # (tick, file order), including order within the same tick
    kind: str
    address: int
    size: int
    seq: int
    squashed: bool


def require(ok, message):
    if not ok:
        raise ValueError(message)


def roi(n):
    profile = f"sq{n}"
    matches = []
    with (RAW / f"o3_joint_{n}.log").open(encoding="utf-8") as log:
        for line in log:
            if not line.lstrip().startswith("{"):
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and entry.get("profile") == profile:
                matches.append(entry)
    require(len(matches) == 1, f"expected one ROI clock record for {profile}")
    m = matches[0]
    lo, hi, period, cycles = (m[k] for k in ("start_ps", "end_ps", "clock_period_ps", "cycles"))
    require(all(type(x) is int for x in (lo, hi, period, cycles))
            and 0 <= lo < hi and period > 0 and (hi - lo) == cycles * period,
            f"invalid ROI clocks for {profile}")
    return lo, hi, period


def distribution(hist, period):
    ticks = sum(t * count for t, count in hist.items())
    return {"n": sum(hist.values()), "sum_ticks": ticks, "sum_cycles": ticks / period,
            "median_cycles": median(hist.elements()) / period if hist else None,
            "mode_cycles": min(hist, key=lambda t: (-hist[t], t)) / period if hist else None,
            "histogram_ticks": {str(t): hist[t] for t in sorted(hist)}}


def partition(pairs, lo, hi, period):
    # Sweep in acceptance order, using the latest *reply* as the union frontier.
    # Keep zero-duration pairs in the ROI as anchors, but give them no coverage.
    gaps = {k: Counter() for k in ("already_committed", "not_yet_committed_total",
                                   "not_yet_committed_precommit", "not_yet_committed_postcommit",
                                   "commit_unknown")}
    counts = Counter(dict(anchors=0, zero_duration_anchors=0, carry_in=0, carry_out=0,
                          accept_before_frontier_reply=0))
    p = dict(matched_service_union=0, prefix=0, suffix=0, no_anchor=0)
    frontier, pair_sum = None, 0
    for request, reply, commit in sorted(pairs, key=lambda pair: pair[0].when):
        h, a = request.when[0], reply.when[0]
        if not (h < hi and (a > lo or h == a == lo)):
            continue
        start, end = max(lo, h), min(hi, a)
        counts["anchors"] += 1
        counts["zero_duration_anchors"] += h == a
        counts["carry_in"] += h < lo
        counts["carry_out"] += a > hi
        pair_sum += end - start
        if frontier is None:
            p["prefix"] = start - lo
            p["matched_service_union"] += end - start
        else:
            last = min(hi, frontier[0])
            p["matched_service_union"] += max(0, end - max(last, start))
            if request.when < frontier:
                counts["accept_before_frontier_reply"] += 1
            else:
                gap = start - last
                if commit is None or commit > request.when:
                    gaps["commit_unknown"][gap] += 1
                elif commit <= frontier:
                    gaps["already_committed"][gap] += 1
                else:
                    post = start - max(last, commit[0])
                    gaps["not_yet_committed_total"][gap] += 1
                    gaps["not_yet_committed_precommit"][gap - post] += 1
                    gaps["not_yet_committed_postcommit"][post] += 1
        frontier = reply.when if frontier is None else max(frontier, reply.when)
    if frontier is None:
        p["no_anchor"] = hi - lo
    else:
        p["suffix"] = hi - min(hi, frontier[0])

    summaries = {k: distribution(v, period) for k, v in gaps.items()}
    p.update({f"between_{k}": v["sum_ticks"] for k, v in summaries.items()
              if k != "not_yet_committed_total"})
    assert all(t >= 0 for t in p.values()) and sum(p.values()) == hi - lo, p
    assert summaries["not_yet_committed_total"]["sum_ticks"] == (
        p["between_not_yet_committed_precommit"] + p["between_not_yet_committed_postcommit"])
    assert counts["anchors"] == (int(frontier is not None) + counts["accept_before_frontier_reply"]
                                 + sum(summaries[k]["n"] for k in
                                       ("already_committed", "not_yet_committed_total", "commit_unknown")))
    return {"partition_ticks": p, "partition_cycles": {k: t / period for k, t in p.items()},
            "gaps": summaries, "anchor_counts": dict(counts),
            "clipped_pair_sum_ticks": pair_sum,
            "overlap_excess_ticks": pair_sum - p["matched_service_union"]}


def analyze(n):
    lo, hi, period = roi(n)
    with gzip.open(RAW / f"sq{n}" / "stores.gz", "rb") as f:
        data = f.read((CAP + 1) * ROW.size)
    require(len(data) <= CAP * ROW.size and len(data) % ROW.size == 0,
            f"sq{n}: oversize or partial probe stream")

    accepts, replies, commits = defaultdict(list), {}, {}
    events, roi_events, occupancy, eligible = Counter(), Counter(), Counter(), Counter()
    pairing = defaultdict(lambda: {"file": Counter(), "roi": Counter()})

    def tally(status, packet):
        pairing[status]["file"][packet.kind] += 1
        if lo <= packet.when[0] < hi:
            pairing[status]["roi"][packet.kind] += 1

    previous_tick = -1
    for i, (tick, seq, address, key, size, sq, aux, flag) in enumerate(ROW.iter_unpack(data)):
        kind, when = chr(flag), (tick, i)
        require(tick >= previous_tick and sq <= n, f"sq{n}: invalid tick order or occupancy at row {i}")
        previous_tick = tick
        events[kind] += 1
        if kind == "Q":
            # Sampler is started one CPU period after the ROI starts.
            if lo < tick <= hi:
                occupancy[sq] += 1
                eligible[aux] += 1
            continue
        if lo <= tick < hi:
            roi_events[kind] += 1
        if kind in ("N", "I", "C"):
            require(seq > 0 and key == 0 and aux <= 1, f"sq{n}: invalid lifecycle row {i}")
            if kind == "C":
                require(seq not in commits, f"sq{n}: duplicate commit sequence {seq}")
                commits[seq] = None if aux else when
            continue

        packet = Packet(when, kind, address, size, seq, bool(aux))
        if kind in ("H", "M"):
            require(key > 0 and seq == 0 and size > 0 and aux == 0, f"sq{n}: invalid accept row {i}")
            accepts[key].append(packet)
        elif kind == "A":
            require(seq > 0 and size > 0 and aux <= 1, f"sq{n}: invalid reply row {i}")
            if key == 0:
                tally("reply_without_id", packet)
            else:
                require(key not in replies, f"sq{n}: duplicate positive reply ID {key}")
                replies[key] = packet
        else:
            raise ValueError(f"sq{n}: unknown kind at row {i}: {kind!r}")

    service = {k: Counter() for k in ("H", "M")}
    commit_to_accept = Counter()
    anomalies = Counter(dict(paired_squashed_reply=0, roi_accept_commit_missing_or_squashed=0,
                             roi_accept_commit_after_accept=0))
    pairs = []
    for key, requests in accepts.items():
        reply = replies.pop(key, None)
        identity = (requests[0].address, requests[0].size)
        require(all((r.address, r.size) == identity for r in requests),
                f"sq{n}: conflicting accept addresses or sizes for ID {key}")
        if reply is not None:
            require((reply.address, reply.size) == identity and requests[-1].when < reply.when,
                    f"sq{n}: conflicting reply address, size, or order for ID {key}")
        if len(requests) > 1:
            status = "ambiguous_repeated_accept_id"
        elif reply is None:
            status = "accept_without_reply"
        else:
            status = "matched"
            request = requests[0]
            commit = None if reply.squashed else commits.get(reply.seq)
            pairs.append((request, reply, commit))
            anomalies["paired_squashed_reply"] += reply.squashed
            h = request.when[0]
            if lo <= h < hi:
                service[request.kind][reply.when[0] - h] += 1
                if commit is None:
                    anomalies["roi_accept_commit_missing_or_squashed"] += 1
                elif commit > request.when:
                    anomalies["roi_accept_commit_after_accept"] += 1
                else:
                    commit_to_accept[h - commit[0]] += 1
        for request in requests:
            tally(status, request)
        if reply is not None:
            tally(status, reply)
    for reply in replies.values():
        tally("reply_id_without_accept", reply)
    statuses = ("matched", "ambiguous_repeated_accept_id", "accept_without_reply",
                "reply_without_id", "reply_id_without_accept")
    packet_counts = {s: {scope: {k: pairing[s][scope][k] for k in "HMA"}
                         for scope in ("file", "roi")} for s in statuses}
    for scope, totals in (("file", events), ("roi", roi_events)):
        assert all(sum(rows[scope][k] for rows in packet_counts.values()) == totals[k] for k in "HMA")
    roi_commits = {seq for seq, when in commits.items() if when is not None and lo <= when[0] < hi}
    paired_commits = {reply.seq for request, reply, commit in pairs
                      if commit is not None and commit <= request.when}
    commit_counts = {"with_valid_paired_request": len(roi_commits & paired_commits),
                     "without_valid_paired_request": len(roi_commits - paired_commits),
                     "squashed_commit_rows": roi_events["C"] - len(roi_commits)}

    return {"roi": {"start_tick": lo, "end_tick": hi, "ticks_per_cycle": period,
                    "cycles": (hi - lo) // period},
            "file_event_counts": dict(events), "roi_event_counts_excluding_Q": dict(roi_events),
            "probe_rows_at_cap": len(data) == CAP * ROW.size,
            "packet_pairing_event_counts": packet_counts, "pair_commit_anomalies": dict(anomalies),
            "roi_commit_sequence_counts": commit_counts,
            "accept_to_reply_by_kind_for_roi_accepts": {k: distribution(v, period) for k, v in service.items()},
            "commit_to_accept_for_roi_accepts_with_valid_commit": distribution(commit_to_accept, period),
            "sq_samples": sum(occupancy.values()), "sq_full_samples": occupancy[n],
            "sampled_occupancy_histogram": {str(k): v for k, v in occupancy.items()},
            "sampled_num_stores_to_wb_histogram": {str(k): v for k, v in eligible.items()},
            "rename_SQFullEvents_reference": RENAME_FULL[n],
            **partition(pairs, lo, hi, period)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", type=Path, default=Path("derived/CPU_SQ_FORENSICS.json"),
                        help="new report path (relative to run root unless absolute)")
    output.add_argument("--no-json", action="store_true", help="print summary only")
    args = parser.parse_args()
    try:
        results = {str(n): analyze(n) for n in RENAME_FULL}
        report = {
            "schema_version": 1,
            "scope": "Qualified real TD-MPC2 + AdaReP Walker LayerNorm, SQ16/32/64 development only; no new fit.",
            "prior_qualification_not_rechecked": {"body_macros": 41579, "body_store_uops": 17914},
            "historical_sq32_cycles": {"gem5": 39946, "analytic": 36983},
            "conventions": [
                "Probe ticks and ROI ps share a timebase. Durations are exact integer ticks over [start,end); Q samples use (start,end].",
                "Pair on positive request ID plus physical address and byte size. Do not infer zero-ID, missing or ambiguous pairs.",
                "Prefix/suffix are relative to matched pairs intersecting the ROI (zero-length pairs inside the ROI anchor gaps). Outside pairs do not bound gaps. If no anchors, assign the entire ROI to no_anchor.",
                "Gaps use matched hits and misses, not the historical hit-only adjacency filter. Use the latest prior reply across overlaps and file order within a tick. Missing, squashed or late commit evidence leaves the gap unknown.",
                "The not-yet-committed total includes its post-commit portion. Neither the partition nor service/gap distributions measure causal exposed stalls or an additive timing correction.",
                "Service distributions use full uncut durations for accepted-in-ROI paired requests. Modes choose the smallest tick value on ties.",
            ],
            "stock_rename_path": {
                "scope": "gem5 24.1.0.2 src/cpu/o3; not reconstructed from the probe. Stock source was outside the accessible workspace and was not rechecked.",
                "occupancy": "sq_probe.cc samples LSQ numStores(0). IEW dispatch inserts SQ entries; completion can remove them (lsq_unit.cc). Q is a physical occupancy snapshot, not rename's credit view.",
                "feedback": "iew.cc dispatch reports dispatchedToSQ; IEW sends freeSQEntries through the delayed IEW-to-rename feedback, and rename caches the value on usedLSQ feedback (rename.cc).",
                "arithmetic": "Rename::calcFreeSQEntries(tid) = cached freeEntries[tid].sqEntries - (storesInProgress[tid] - fromIEW->iewInfo[tid].dispatchedToSQ). Newly renamed stores enter the in-progress count; dispatch feedback removes them. The subtraction credits the arriving dispatch feedback once in the check before the in-progress counter is updated.",
                "blocking": "The store admission check in rename.cc can increment SQFullEvents via the SQ full-stat path when effective credits are exhausted, even when a Q snapshot is not full. Neither count is an exposed stall duration.",
                "counter_source": "derived/CPU_SQ_DEV_OBSERVATIONS.json (recorded values, not derived from Q samples)",
            },
            "profiles": results,
        }
        if not args.no_json:
            text = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
            with (RUN / args.json).open("x", encoding="utf-8") as out:
                out.write(text)
    except (OSError, EOFError, KeyError, ValueError) as exc:
        parser.exit(1, f"sq_forensics: {exc}\n")

    for n, result in results.items():
        p = result["partition_cycles"]
        g = result["gaps"]
        counts = result["packet_pairing_event_counts"]
        unresolved = sum(sum(v["roi"].values()) for k, v in counts.items() if k != "matched")
        print(f"SQ{n}: ROI {result['roi']['cycles']} cycles; matched coverage {p['matched_service_union']:.3f}; "
              f"prefix/suffix {p['prefix']:.3f}/{p['suffix']:.3f}; no-anchor {p['no_anchor']:.3f}; "
              f"gaps committed {p['between_already_committed']:.3f}, "
              f"not yet committed {g['not_yet_committed_total']['sum_cycles']:.3f} "
              f"(post-commit {p['between_not_yet_committed_postcommit']:.3f}), "
              f"commit unknown {p['between_commit_unknown']:.3f} cycles; "
              f"unresolved H/M/A rows in ROI {unresolved}; "
              f"Q full {result['sq_full_samples']}/{result['sq_samples']} vs rename SQFullEvents "
              f"{result['rename_SQFullEvents_reference']} (prior observation).")
    print("Matched trace intervals are not exposed stall cycles; Q occupancy is not rename credit availability.")


if __name__ == "__main__":
    main()
