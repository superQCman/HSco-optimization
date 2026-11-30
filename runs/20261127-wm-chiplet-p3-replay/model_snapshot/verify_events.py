"""Recompute coverage, causality, capacity, traffic and time from emitted JSONL."""
import argparse
from collections import Counter, defaultdict
from functools import reduce
import gzip
import hashlib
import json
from math import gcd
from pathlib import Path
import struct

from jsonschema import validators

RUN = Path(__file__).resolve().parents[1]


def read(file):
    return json.loads(file.read_bytes())


def file_hash(file):
    sha = hashlib.sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def interval_partition(ranges, end):
    cursor = 0
    for a, b in sorted(ranges):
        assert a == cursor and b > a, (cursor, a, b)
        cursor = b
    assert cursor == end, (cursor, end)


def check_rectangle_group(rectangles, shape):
    # Check for holes and duplicates along batch, M and N, independently of the mapper.
    banks = defaultdict(lambda: defaultdict(list))
    for b, m0, m1, n0, n1, _ in rectangles:
        banks[b][m0, m1].append((n0, n1))
    batch, m, n = shape if len(shape) == 3 else (1, *shape)
    assert set(banks) == set(range(batch)), "uncovered batch"
    for rows in banks.values():
        interval_partition(rows, m)
        for columns in rows.values():
            interval_partition(columns, n)


def check_tile(event, ir_op, in_flight, rectangles):
    sequence = ("allocation", "configuration", "dram_read", "d2d_message", "dma_read",
                "npu_compute", "dma_write", "d2d_message", "dram_write", "free")
    tile = event["tile"]
    kind, coords = event["kind"], tuple(event["block"])
    b, m0, m1, n0, n1, k = coords
    assert k == ir_op["inputs"][-2]["shape"][-1]
    m, n = m1 - m0, n1 - n0
    act, weight = 4 * m * k, 4 * k * n
    bias = 4 * n if ir_op["name"] == "aten.addmm.default" else 0
    out = 4 * m * n
    storage = act + weight + bias + out
    if kind == "allocation":
        assert tile not in in_flight and coords not in rectangles
        assert event["memory"] == [f"sram.{tile}", storage]
        in_flight[tile] = (coords, 0, event["id"])
        return
    block, prev, ident = in_flight[tile]
    pos = prev + 1
    assert block == coords and kind == sequence[pos] and ident in event["deps"]
    in_flight[tile] = (coords, pos, event["id"])
    if pos == 1:
        assert event["resource"] == f"npu.{tile}" and event["cycles"] > 0
    if pos in (2, 3, 4):
        assert event["payload_bytes"] == act + weight + bias
    if pos in (6, 7, 8):
        assert event["payload_bytes"] == out
    if pos == 2:
        assert event["operand_bytes"] == [act, weight, bias]
        assert event["versions"] == [[v["object"], v["version"]] for v in ir_op["inputs"]]
    if pos == 3:
        assert event["direction"] == "cpu_to_npu"
    if pos == 5:
        assert event["macs"] == m * n * k and event["resource"] == f"npu.{tile}"
    if pos == 7:
        assert event["direction"] == "npu_to_cpu"
    if pos == 8:
        assert event["versions"] == [[v["object"], v["version"]] for v in ir_op["outputs"]]
    if pos == 9:
        assert event["memory"] == [f"sram.{tile}", -storage]
        rectangles.add(coords)
        del in_flight[tile]


def check_case(name, ir, schema):
    dir_path = RUN / "derived" / f"candidate_{name}"
    event_file = dir_path / "physical_events.jsonl.gz"
    result = read(dir_path / "evaluation_result.json")
    validator = validators.validator_for(schema, default=validators.Draft7Validator)
    validator(schema).validate(result)
    cfg = read(RUN / "configs" / f"effective_{name}.json")
    expected = result["conditional_event_replay"]
    hw = cfg["effective"]["hardware"]
    clocks = {key: hw[key + "_hz"] for key in ("cpu", "dma", "d2d", "dram")}
    mem = {"dram": hw["dram_capacity_bytes"]}
    slots = {"cpu": hw["cpu_cores"], "dma": hw["dma_engines"],
             "d2d": hw["d2d_links"], "dram": hw["dram_controllers"]}
    for tile in range(hw["npu_tiles_per_chiplet"]):
        clocks[f"npu.{tile}"] = hw["npu_hz"]
        mem[f"sram.{tile}"] = hw["npu_sram_bytes_per_tile"]
        slots[f"npu.{tile}"] = 1
    tick_hz = reduce(lambda a, b: a * b // gcd(a, b), clocks.values(), 1)
    assert tick_hz == expected["tick_hz"]
    goals = ir["nodes"]
    finish_at = [-1] * expected["event_count"]
    done = []
    usage = Counter()
    peak = Counter()
    peak_total = 0
    slot_last = {}
    counts = Counter()
    busy = Counter({resource: 0 for resource in slots})
    wait = Counter({resource: 0 for resource in slots})
    cause = Counter()
    traffic = Counter()
    steps = {}
    versions = {}
    alive = set()
    flight = {}
    rectangles = set()
    previous_start = 0
    seen_ops = 0
    macs_for_op = 0
    with gzip.open(event_file, "rt") as stream:
        for line in stream:
            event = json.loads(line)
            eid, opid, kind, res = (event[k] for k in ("id", "op", "kind", "resource"))
            ready, start, end = (event[k] for k in ("ready", "start", "finish"))
            counts[kind] += 1
            assert 0 <= eid < len(finish_at) and finish_at[eid] < 0
            dependencies = event["deps"]
            assert all(0 <= dep < eid and finish_at[dep] >= 0 for dep in dependencies)
            assert ready == event["enqueued"] == max((finish_at[d] for d in dependencies), default=0)
            assert ready <= start <= end and previous_start <= start
            previous_start = start
            finish_at[eid] = end
            if opid is not None:
                assert opid == seen_ops
                ir_op = goals[opid]
                visible = ir_op["visibility_event"]
                if visible is not None:
                    assert done[visible] <= start, "used a hidden branch"
            if res is None:
                assert event["clock_hz"] is None and event["slot"] is None and event["cycles"] == 0
                assert end == start == ready
            else:
                assert 0 <= event["slot"] < slots[res]
                rslot = (res, event["slot"])
                last = slot_last.get(rslot)
                assert event["resource_previous"] == last
                earliest = finish_at[last] if last is not None else 0
                assert start == max(ready, earliest), "double-counted wait or overlapped capacity"
                hz = clocks[res]
                assert hz == event["clock_hz"] and tick_hz % hz == 0
                assert end - start == event["cycles"] * (tick_hz // hz)
                assert event["cycles"] > 0
                slot_last[rslot] = eid
                busy[res] += end - start
                wait[res] += start - ready
                if start > ready:
                    cause[f"{kind}:{res}"] += start - ready
            if "memory" in event:
                pool, delta = event["memory"]
                usage[pool] += delta
                assert 0 <= usage[pool] <= mem[pool]
                peak[pool] = max(peak[pool], usage[pool])
                peak_total = max(peak_total, sum(usage.values()))
                if pool == "dram":
                    objs = event["objects"]
                    size = sum(ir["objects"][i]["storage_bytes"] for i in objs)
                    if kind == "free":
                        assert delta == -size
                        for i in objs:
                            alive.remove(i)
                            versions.pop(i)
                    else:
                        assert delta == size
                        for i in objs:
                            assert i not in alive and i not in versions
                            alive.add(i)
                            if kind in {"initial_in_dram", "runtime_literal"}:
                                versions[i] = 0
            if "tile" in event:
                check_tile(event, ir_op, flight, rectangles)
            if kind in {"dram_read", "dram_write", "d2d_message", "dma_read", "dma_write"}:
                payload = event["payload_bytes"]
                assert payload > 0
                traffic[kind + "_payload_bytes"] += payload
                if res == "d2d":
                    align = hw["d2d_alignment_bytes"]
                    wire = hw["d2d_header_bytes"] + ((payload + align - 1) // align) * align
                    traffic["d2d_wire_bytes"] += wire
                else:
                    wire = payload
                rate = hw[res + "_bytes_per_cycle"]
                assert event["wire_bytes"] == wire
                assert event["cycles"] == hw[res + "_setup_cycles"] + ((wire + rate - 1) // rate)
            if kind == "dram_read":
                for obj, ver in event["versions"]:
                    assert versions[obj] == ver, "read before target commit or after retire"
            if kind == "npu_compute":
                traffic["gemm_blocks"] += 1
                traffic["npu_macs"] += event["macs"]
                macs_for_op += event["macs"]
            if kind == "logical_done":
                assert not flight
                if "logical_work" in ir_op:
                    assert macs_for_op == ir_op["logical_work"]["macs"]
                    check_rectangle_group(rectangles, ir_op["outputs"][0]["shape"])
                else:
                    assert macs_for_op == 0 and not rectangles
                macs_for_op = 0
                rectangles.clear()
                for parent in ir_op["dependencies"]:
                    assert done[parent] <= start
                for obj, ver in event["commits"]:
                    assert obj in alive and ver == versions.get(obj, -1) + 1
                    versions[obj] = ver
                if ir_op["name"] == "action_ready":
                    steps[str(ir_op["logical_step"])] = end
                done.append(end)
                seen_ops += 1

    assert seen_ops == len(goals) and min(finish_at) == 0
    assert peak_total == expected["peak_combined_bytes"] and dict(peak) == expected["peak_bytes_by_pool"]
    assert dict(usage) == expected["final_bytes_by_pool"]
    assert dict(counts) == expected["counts_by_kind"]
    assert dict(busy) == expected["busy_ticks_by_resource"] and dict(wait) == expected["queue_ticks_by_resource"]
    assert dict(cause) == expected["queue_ticks_by_event_and_resource"]
    assert dict(traffic) == expected["traffic_and_work"]
    assert steps == expected["step_action_completion_ticks"]
    assert max(finish_at) == expected["makespan_ticks"] == max(steps.values())
    assert traffic["d2d_message_payload_bytes"] == traffic["dma_read_payload_bytes"] + traffic["dma_write_payload_bytes"]
    assert result["input_hash"] == ir["metadata"]["trajectory_sha256"]
    assert result["effective_config_hash"] == cfg["effective_config_hash"]
    assert result["metrics"]["target_latency_s"] == max(finish_at) / tick_hz > 0
    assert result["quality"]["status"] == "passed" and result["calibration_status"] == "uncalibrated"
    assert result["result_status"] == "approximate"
    assert result["constraints"] == {"functional": "feasible", "structural": "feasible", "ppa": "unknown"}
    qualified = read(RUN / "raw/P2/td_capture/equivalence.json")[name]
    assert qualified["captured_source_sha256"] == ir["metadata"]["raw_sha256"]["trace.json"]
    assert traffic["gemm_blocks"] == qualified["macro_block_count"]
    print(f"{name}: {sum(counts.values())} events; {seen_ops} logical commits, {len(steps)} actions; verified")
    return {
        "candidate": name, "hardware_hash": result["hardware_hash"], "effective_config_hash": result["effective_config_hash"],
        "trace_hash": result["input_hash"], "structural": result["constraints"]["structural"],
        "functional": result["constraints"]["functional"], "model_status": result["calibration_status"],
        "valid_target_latency_s": result["metrics"]["target_latency_s"], "event_sha256": file_hash(event_file),
        "makespan_ticks": max(finish_at), "tick_hz": tick_hz,
        "event_model_latency_s": max(finish_at) / tick_hz, "event_count": sum(counts.values()),
        "traffic_and_work": dict(traffic), "peak_bytes_by_pool": dict(peak),
        "d2d_busy_ticks": busy["d2d"], "d2d_queue_ticks": wait["d2d"],
        "representative_op": expected["representative_addmm_m512_n512_k512"],
    }


def check_exact_capture():
    raw = RUN / "raw/P2/td_capture"
    a, b, c = (read(raw / name) for name in ("t0.json", "trace.json", "B_rollout.json"))

    def encode(t):
        buf = bytearray()
        for step in t["steps"]:
            for field in ("observation", "action", "next_observation"):
                vals = step[field]
                buf.extend(struct.pack("<" + "f" * len(vals), *vals))
            buf.extend(struct.pack("<d", step["reward"]))
        return buf

    xa, xb = encode(a), encode(b)
    assert xa == xb
    if read(raw / "qualification.json")["all_three_bitwise_match"]:
        assert xa == encode(c)
    return hashlib.sha256(xa).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    ir_path = RUN / "workloads/tdmpc2_adarep/logical_ir.json"
    ir = read(ir_path)
    schema = read(RUN / "configs/task_pack/schemas/evaluation_result.schema.json")
    a, b = [check_case(name, ir, schema) for name in "AB"]
    assert a["trace_hash"] == b["trace_hash"] and a["tick_hz"] == b["tick_hz"]
    assert a["hardware_hash"] != b["hardware_hash"]
    assert a["traffic_and_work"]["npu_macs"] == b["traffic_and_work"]["npu_macs"]
    t_a, t_b = a["traffic_and_work"], b["traffic_and_work"]
    time_diff = (b["makespan_ticks"] - a["makespan_ticks"]) / a["tick_hz"]
    pair = {
        "source": "real paired Walker trajectory", "target_scoring": "functional gate passed; analytic event result is uncalibrated",
        "source_capture_bitwise_digest": check_exact_capture(),
        "logical_ir_file_sha256": file_hash(ir_path), "candidates": [a, b],
        "B_minus_A": {"event_model_latency_s": time_diff,
                      "event_model_percent_of_A": 100 * (b["makespan_ticks"] - a["makespan_ticks"]) / a["makespan_ticks"],
                      "gemm_blocks": t_b["gemm_blocks"] - t_a["gemm_blocks"],
                      "d2d_payload_bytes": t_b["d2d_message_payload_bytes"] - t_a["d2d_message_payload_bytes"],
                      "d2d_wire_bytes": t_b["d2d_wire_bytes"] - t_a["d2d_wire_bytes"]},
    }
    if args.output:
        with args.output.open("x") as f:
            json.dump(pair, f, indent=2, allow_nan=False)
            f.write("\n")
    print(json.dumps({k: v for k, v in pair.items() if k != "candidates"}))


if __name__ == "__main__":
    main()
