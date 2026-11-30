"""Emit conditional target events for the measured controller prefix."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from math import prod
from pathlib import Path
import resource
import sys
import time

from cpu_cost import CYCLES_PER_UNIT, cpu_work
from event_queue import Scheduler
from mapping import block_bytes, blocks, classify, digest, gemm


def ceil_div(n, d):
    return (n + d - 1) // d


def resources(hw):
    out = {"cpu": (hw["cpu_hz"], hw["cpu_cores"]), "dma": (hw["dma_hz"], hw["dma_engines"]),
           "d2d": (hw["d2d_hz"], hw["d2d_links"]), "dram": (hw["dram_hz"], hw["dram_controllers"])}
    out.update({f"npu.{i}": (hw["npu_hz"], 1) for i in range(hw["npu_tiles_per_chiplet"])})
    return out


def capacities(hw):
    caps = {"dram": hw["dram_capacity_bytes"]}
    caps.update({f"sram.{i}": hw["npu_sram_bytes_per_tile"] for i in range(hw["npu_tiles_per_chiplet"])})
    return caps


class InvalidEvaluation(ValueError):
    pass


class ChipletReplay:
    def __init__(self, config, sink, local_costs=None):
        self.hw = hw = config["hardware"]
        self.policy = config["policy"]
        self.local_costs = local_costs
        self.scheduler = Scheduler(resources(hw), self.record)
        self.capacity = capacities(hw)
        self.current_bytes = Counter()
        self.peak_bytes = Counter()
        self.peak_combined = 0
        self.totals = Counter()
        self.operators = Counter()
        self.per_step = {}
        self.role = None
        self.sink = sink
        self.live = {}
        self.ready_version = {}
        self.latest = None
        self.logical_completions = []
        self.shape_example = None

    def record(self, event):
        memory = event.get("memory")
        if memory:
            pool, delta = memory
            resident = self.current_bytes[pool] + delta
            if not 0 <= resident <= self.capacity[pool]:
                raise InvalidEvaluation(f"{pool} capacity/lifetime violation: {resident} bytes")
            self.current_bytes[pool] = resident
            self.peak_bytes[pool] = max(self.peak_bytes[pool], resident)
            self.peak_combined = max(self.peak_combined, sum(self.current_bytes.values()))
        kind, res = event["kind"], event["resource"]
        if kind in {"dram_read", "dram_write", "dma_read", "dma_write", "d2d_message"}:
            self.totals[f"{kind}_payload_bytes"] += event["payload_bytes"]
            if res == "d2d":
                self.totals["d2d_wire_bytes"] += event["wire_bytes"]
        if kind == "npu_compute":
            self.totals["npu_macs"] += event["macs"]
            self.totals["gemm_blocks"] += 1
        self.sink(event)

    def transfer(self, batch, resource, kind, byte_count, deps, **detail):
        charged = byte_count
        if resource == "d2d":
            align = self.hw["d2d_alignment_bytes"]
            charged = self.hw["d2d_header_bytes"] + ceil_div(byte_count, align) * align
        cycles = self.hw[f"{resource}_setup_cycles"] + ceil_div(charged, self.hw[f"{resource}_bytes_per_cycle"])
        if self.local_costs is not None and resource == "dma":
            cycles = self.local_costs.dma(kind, byte_count, cycles)
        return batch.add(kind, resource, cycles, deps, payload_bytes=byte_count, wire_bytes=charged, **detail)

    def preload(self, objects):
        batch = self.scheduler.batch(None)
        initial = [o for o in objects if o["origin"] in {"checkpoint", "controller_init"}]
        for obj in initial:
            self.allocate(obj, batch, [], "initial_in_dram")
        start = batch.add("model_ready", None, 0, range(batch.first, batch.first + len(batch.events)))
        self.scheduler.run(batch)
        for obj in initial:
            self.ready_version[obj["object_id"]] = (0, start)
        self.latest = start

    def allocate(self, record, batch, deps, kind="allocation"):
        obj, size = record["object_id"], record["storage_bytes"]
        if obj in self.live:
            raise InvalidEvaluation(f"double allocation for {obj}")
        self.live[obj] = size
        return batch.add(kind, None, 0, deps, memory=("dram", size), objects=[obj])

    def retire(self, objs, batch, deps):
        if not all(obj in self.live and obj in self.ready_version for obj in objs):
            raise InvalidEvaluation("logical retirement of an unavailable object")
        size = sum(self.live.pop(obj) for obj in objs)
        for obj in objs:
            del self.ready_version[obj]
        return batch.add("free", None, 0, deps, memory=("dram", -size), objects=objs)

    def cpu_operator(self, batch, row, deps):
        family, work, read, write = cpu_work(row)
        inp = [[v["object"], v["version"]] for v in row["inputs"]]
        out = [[v["object"], v["version"]] for v in row["outputs"] if v["object"] in row["produced"]]
        if family == "metadata":
            return batch.add("compute", "cpu", self.hw["cpu_view_cycles"], deps, operator_family=family)
        if read:
            deps = [self.transfer(batch, "dram", "dram_read", read, deps, versions=inp, operand_scope="cpu")]
        compute = batch.add("compute", "cpu", self.hw["cpu_setup_cycles"] + work * CYCLES_PER_UNIT[family],
                            deps, operator_family=family, work_units=work)
        if write:
            return self.transfer(batch, "dram", "dram_write", write, [compute], versions=out, operand_scope="cpu")
        return compute

    def npu_operator(self, batch, row, spec, deps):
        tile_count = self.hw["npu_tiles_per_chiplet"]
        row_dim, col_dim = self.hw["npu_array_rows"], self.hw["npu_array_cols"]
        dispatch = batch.add("compute", "cpu", self.hw["cpu_dispatch_cycles"], deps, operator_family="npu_dispatch")
        tile_tails = [dispatch] * tile_count
        versions = [[v["object"], v["version"]] for v in row["inputs"]]
        output = [[v["object"], v["version"]] for v in row["outputs"]]
        use_count = total = 0
        sample = self.shape_example is None and (spec.batch, spec.m, spec.n, spec.k, spec.bias) == (1, 512, 512, 512, True)
        sample_traffic = 0
        try:
            all_blocks = blocks(spec, self.hw, self.policy)
            for idx, bounds in enumerate(all_blocks):
                tile = idx % tile_count
                b, m0, m1, n0, n1 = bounds
                m, n = m1 - m0, n1 - n0
                act, weights, bias, acc = block_bytes(m, n, spec.k, spec.bias)
                read = act + weights + bias
                need = read + acc
                block_id = [b, m0, m1, n0, n1, spec.k]
                common = {"tile": tile, "block": block_id}
                alloc = batch.add("allocation", None, 0, [tile_tails[tile]],
                                  memory=(f"sram.{tile}", need), **common)
                setup = batch.add("configuration", f"npu.{tile}", self.hw["npu_config_cycles"], [alloc], **common)
                fetched = self.transfer(batch, "dram", "dram_read", read, [setup],
                                        versions=versions, operand_bytes=[act, weights, bias], **common)
                delivered = self.transfer(batch, "d2d", "d2d_message", read, [fetched], direction="cpu_to_npu", **common)
                rd = self.transfer(batch, "dma", "dma_read", read, [delivered], **common)
                cycles = ceil_div(m, row_dim) * ceil_div(n, col_dim) * (spec.k + row_dim + col_dim - 2)
                if spec.bias:
                    cycles += ceil_div(m * n, row_dim * col_dim)
                if self.local_costs is not None:
                    cycles = self.local_costs.compute(m, n, spec.k, int(spec.bias), cycles)
                macs = m * n * spec.k
                result = batch.add("npu_compute", f"npu.{tile}", cycles, [rd], macs=macs, **common)
                wr = self.transfer(batch, "dma", "dma_write", acc, [result], **common)
                back = self.transfer(batch, "d2d", "d2d_message", acc, [wr], direction="npu_to_cpu", **common)
                wrback = self.transfer(batch, "dram", "dram_write", acc, [back], versions=output, **common)
                tile_tails[tile] = batch.add("free", None, 0, [wrback],
                                             memory=(f"sram.{tile}", -need), **common)
                total += macs
                use_count += 1
                sample_traffic += need
        except ValueError as exc:
            raise InvalidEvaluation(str(exc)) from exc
        if total != spec.macs:
            raise InvalidEvaluation("GEMM tiling changed logical MAC count")
        if sample:
            self.shape_example = {"logical_op_id": row["event_id"], "blocks": use_count,
                                  "useful_macs": total, "payload_bytes": sample_traffic}
        return batch.add("barrier", None, 0, tile_tails, completed_tiles=tile_count)

    def lower(self, ir):
        objects = ir["objects"]
        self.preload(objects)
        for row in ir["nodes"]:
            op, name = row["event_id"], row["name"]
            batch = self.scheduler.batch(op)
            deps = [self.latest]
            for logical in row["dependencies"]:
                deps.append(self.logical_completions[logical])
            for obj in row["scalar_literals"]:
                deps.append(self.allocate(objects[obj], batch, deps, "runtime_literal"))
            for view in row.get("inputs", [row["input"]] if "input" in row else []):
                obj, ver = view["object"], view["version"]
                if obj in row["scalar_literals"]:
                    continue
                ready_ver, event = self.ready_version[obj]
                if ready_ver != ver:
                    raise InvalidEvaluation(f"stale input storage {obj}:{ver} in event {op}")
                deps.append(event)

            produced = {}
            if name == "observation_ready":
                obj = row["output"]["object"]
                deps.append(self.allocate(objects[obj], batch, deps, "external_observation"))
                produced[obj] = 0
            for obj in row.get("produced", []):
                if obj not in self.live:
                    deps.append(self.allocate(objects[obj], batch, deps))
                    produced[obj] = 0
                elif obj in self.ready_version:
                    produced[obj] = self.ready_version[obj][0] + 1
                else:
                    raise InvalidEvaluation(f"object {obj} allocated without a valid version")

            if name == "retire_storage":
                done = self.retire(row["free"], batch, deps)
            elif name == "branch_visible":
                done = batch.add("compute", "cpu", self.hw["cpu_dispatch_cycles"] + self.hw["cpu_setup_cycles"],
                                 deps, operator_family="adarep_monitor_scalar_control")
            elif name.startswith("aten."):
                spec = gemm(name, [(v["shape"], v["dtype"]) for v in row["inputs"]], row["scalars"])
                self.operators[f"{name}:{'npu' if spec else 'cpu'}"] += 1
                done = self.npu_operator(batch, row, spec, deps) if spec else self.cpu_operator(batch, row, deps)
            else:
                done = batch.add(name, None, 0, deps)
            commit = batch.add("logical_done", None, 0, [done],
                               commits=[[obj, ver] for obj, ver in produced.items()],
                               literal_objects=row["scalar_literals"])
            self.scheduler.run(batch)
            self.latest = commit
            self.logical_completions.append(commit)
            for obj, ver in produced.items():
                self.ready_version[obj] = (ver, commit)
            for obj in row["scalar_literals"]:
                self.ready_version[obj] = (0, commit)
            if name == "action_ready":
                completion = self.scheduler.ends[commit]
                self.per_step[str(row["logical_step"])] = completion
        return self.measurement()

    def measurement(self):
        sched = self.scheduler
        if not self.per_step or max(self.per_step.values()) != sched.last_end:
            raise InvalidEvaluation("trailing work past final action or absent action boundary")
        if any(count for name, count in self.current_bytes.items() if name.startswith("sram.")):
            raise InvalidEvaluation("tile allocations left after final action")
        return {
            "tick_hz": sched.tick_hz, "makespan_ticks": sched.last_end,
            "conditional_event_makespan_s": sched.last_end / sched.tick_hz,
            "step_action_completion_ticks": self.per_step, "event_count": len(sched.ends),
            "counts_by_kind": dict(sched.by_kind), "operator_counts": dict(self.operators),
            "busy_ticks_by_resource": dict(sched.busy_ticks), "queue_ticks_by_resource": dict(sched.queued_ticks),
            "queue_ticks_by_event_and_resource": dict(sched.cause_ticks),
            "peak_bytes_by_pool": dict(self.peak_bytes), "peak_combined_bytes": self.peak_combined,
            "final_bytes_by_pool": dict(self.current_bytes), "traffic_and_work": dict(self.totals),
            "representative_addmm_m512_n512_k512": self.shape_example,
        }


def evaluate(request, local_costs=None):
    """Evaluate one frozen request; leave score null on unsupported semantic reuse."""
    started = time.perf_counter()
    cpu_started = time.process_time()
    config_path, ir_path, output, equivalence_file = (Path(request[k]) for k in
                                                       ("config", "logical_ir", "output", "equivalence"))
    effective_record = json.loads(config_path.read_bytes())
    effective, candidate = effective_record["effective"], effective_record["name"]
    if digest(effective) != effective_record["effective_config_hash"]:
        raise ValueError("effective configuration hash mismatch")
    hw, policy = effective["hardware"], effective["policy"]
    if digest(hw) != effective_record["hardware_hash"] or digest(policy) != effective_record["policy_hash"]:
        raise ValueError("hardware or policy hash mismatch")
    ir_bytes = ir_path.read_bytes()
    ir = json.loads(ir_bytes)
    meta = ir["metadata"]
    if meta["scenario"] != effective["scenario"] or meta["sample_type"] != "real_closed_loop":
        raise ValueError("request and real trace disagree")
    legality, error = classify(hw, policy)
    result_status = legality
    model = None
    numerical = json.loads(equivalence_file.read_bytes())[candidate]
    if numerical["effective_config_hash"] != effective_record["effective_config_hash"]:
        raise ValueError("functional evidence belongs to a different configuration")
    qualification = json.loads((equivalence_file.parent / "qualification.json").read_bytes())
    if (qualification["status"] != "passed" or not numerical["pass"]
            or qualification["paired_evidence_sha256"] != sha256(equivalence_file.read_bytes()).hexdigest()
            or numerical["captured_source_sha256"] != meta["raw_sha256"]["trace.json"]
            or qualification["capture_raw_source_sha256"] != meta["raw_sha256"]["trace.json"]):
        raise ValueError("the candidate has no passed qualification for this IR")
    if request.get("run_id") != ir_path.resolve().parents[2].name:
        raise ValueError("request belongs to a different run")
    output.mkdir(parents=True, exist_ok=False)
    if legality == "valid":
        try:
            with gzip.open(output / "physical_events.jsonl.gz", "wt", compresslevel=1) as stream:
                replay = ChipletReplay(effective, lambda row: stream.write(json.dumps(row, separators=(",", ":")) + "\n"), local_costs)
                model = replay.lower(ir)
            actual = model["traffic_and_work"]["gemm_blocks"]
            if actual != numerical["macro_block_count"]:
                raise InvalidEvaluation("modeled macroblocks differ from the qualified functional mapping")
            if sum(v for k, v in model["operator_counts"].items() if k.endswith(":npu")) != numerical["gemm_comparisons"]:
                raise InvalidEvaluation("modeled GEMM count differs from the qualified trace")
            result_status, error = "approximate", None
        except LookupError as exc:
            result_status, error = "unsupported", str(exc)
        except InvalidEvaluation as exc:
            result_status, error, model = "invalid", str(exc), None
    metrics = {
        "target_latency_s": model["conditional_event_makespan_s"] if result_status == "approximate" else None,
        "peak_memory_bytes": model["peak_combined_bytes"] if model else None,
        "energy_j": None, "area_mm2": None, "average_power_w": None,
    }
    site = request["run_id"]
    evidence = str(equivalence_file)
    quality = "passed" if numerical["pass"] else "failed"
    result = {
        "schema_version": "1.0", "run_id": site, "workload_id": meta["workload_id"],
        "scenario_id": meta["scene_id"], "hardware_id": candidate, "policy_id": policy["id"],
        "input_hash": meta["trajectory_sha256"], "logical_ir_file_sha256": sha256(ir_bytes).hexdigest(),
        "effective_config_hash": effective_record["effective_config_hash"],
        "hardware_hash": effective_record["hardware_hash"], "fidelity": "analytic_event",
        "result_status": result_status, "calibration_status": "uncalibrated",
        "scope": {"timing_window": effective["scenario"]["timing_window"], "cold_warm": "cold",
                  "assumptions": ["address-independent", "exact rational clock conversion",
                                  "serialized ATen issue", "checkpoint preloaded into CPU-attached DRAM",
                                  "source branches bound to paired common-FP32 functional evidence",
                                  "timing is excluded from selection when the numerical equivalence gate fails"]},
        "metrics": metrics, "conditional_event_replay": model,
        "constraints": {"functional": "feasible" if numerical["pass"] else "infeasible",
                        "structural": "feasible" if model else "unknown", "ppa": "unknown"},
        "quality": {"status": quality, "metrics": numerical, "contract_ref": "configs/TD_SCENARIO.json"},
        "support": {"in_support": bool(model), "extrapolation": None, "reason": error,
                    "missing_mechanisms": ["detailed CPU/NPU calibration", "SRAM banks/ports",
                                           "physical link and DRAM controller", "PPA",
                                           "target-sourced full episode quality"]},
        "provenance": {"model_version": effective["model_version"], "parameter_version": effective["parameter_version"],
                       "raw_logs": ["raw/P2/td_capture/qualification.json", "raw/P2/td_capture/equivalence.json",
                                    f"raw/P3/evaluate_{candidate}.log", evidence],
                       "reference_independence": "not_a_reference"},
        "cost": {"evaluator_wall_time_s": time.perf_counter() - started,
                 "cpu_core_seconds": time.process_time() - cpu_started, "gpu_seconds": 0,
                 "cache_hit": False, "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},
    }
    if local_costs is not None:
        result["provenance"].update(local_costs.provenance(effective_record["effective_config_hash"]))
    with (output / "evaluation_result.json").open("x") as stream:
        json.dump(result, stream, allow_nan=False, indent=2)
        stream.write("\n")
    print(json.dumps({key: value for key, value in result.items()
                      if key in ("hardware_id", "result_status", "metrics", "conditional_event_replay", "cost")}))
    return result


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: evaluate.py REQUEST.json")
    evaluation = evaluate(json.loads(Path(sys.argv[1]).read_text()))
    sys.exit(0 if evaluation["result_status"] == "approximate" else 1)
