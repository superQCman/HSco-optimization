"""Directed mechanism tests. The inputs here are synthetic, never WM evidence."""
import json
from pathlib import Path
import unittest

from cpu_cost import cpu_work
from evaluate import ChipletReplay
from event_queue import Scheduler
from mapping import Gemm, arithmetic_layout, block_bytes, blocks, classify


RUN = Path(__file__).resolve().parents[1]
CONFIGS = {name: json.loads((RUN / f"configs/effective_{name}.json").read_text())["effective"] for name in "AB"}


class QueueTests(unittest.TestCase):
    def test_exact_clocks_and_fork_join(self):
        events = []
        sim = Scheduler({"cpu": (3, 1), "tile": (5, 1)}, events.append)
        chunk = sim.batch(0)
        start = chunk.add("setup", "cpu", 2, [])
        left = chunk.add("left", "cpu", 3, [start])
        right = chunk.add("right", "tile", 2, [start])
        finish = chunk.add("join", None, 0, [left, right])
        sim.run(chunk)
        self.assertEqual(sim.tick_hz, 15)
        self.assertEqual([sim.ends[i] for i in (start, left, right, finish)], [10, 25, 16, 25])
        self.assertEqual(sim.queued_ticks["cpu"], 0)
        self.assertEqual(sim.queued_ticks["tile"], 0)

    def test_two_slots_and_no_overbook(self):
        events = []
        sim = Scheduler({"cpu": (1, 2)}, events.append)
        chunk = sim.batch(0)
        jobs = [chunk.add("work", "cpu", 7, []) for _ in range(3)]
        finish = chunk.add("join", None, 0, jobs)
        sim.run(chunk)
        self.assertEqual([(r["start"], r["finish"]) for r in events[:3]], [(0, 7), (0, 7), (7, 14)])
        self.assertEqual(sim.ends[finish], 14)

    def test_fifo_backpressure_reaches_consumer(self):
        events = []
        sim = Scheduler({"link": (1, 1), "slow_producer": (1, 1), "fast_producer": (1, 1),
                         "tile": (1, 1)}, events.append)
        chunk = sim.batch(0)
        chunk.add("busy", "link", 10, [])
        slow = chunk.add("produce", "slow_producer", 3, [])
        fast = chunk.add("produce", "fast_producer", 2, [])
        late = chunk.add("send", "link", 4, [slow])
        early = chunk.add("send", "link", 4, [fast])
        compute = chunk.add("compute", "tile", 1, [late])
        sim.run(chunk)
        records = {r["id"]: r for r in events}
        self.assertEqual(records[early]["start"], 10)
        self.assertEqual(records[late]["start"], 14)
        self.assertEqual(records[compute]["start"], 18)
        self.assertEqual(sim.queued_ticks["link"], 19)
        self.assertEqual(sim.ends[compute], 19)


def view(obj, shape):
    return {"object": obj, "version": 0, "shape": shape, "dtype": "float32", "item_bytes": 4}


def synthetic_ir():
    m, n, k = 129, 130, 518
    shapes = ([n], [m, k], [k, n], [m, n])
    sizes = (n, m * k, k * n, m * n)
    objects = [{"object_id": i, "storage_bytes": size * 4,
                "origin": "checkpoint" if i < 3 else "operator"} for i, size in enumerate(sizes)]
    op = {"event_id": 0, "name": "aten.addmm.default", "logical_step": 0,
          "inputs": [view(i, shapes[i]) for i in range(3)], "outputs": [view(3, shapes[-1])],
          "scalars": {}, "produced": [3], "scalar_literals": [], "dependencies": []}
    action = {"event_id": 1, "name": "action_ready", "logical_step": 0, "input": view(3, shapes[-1]),
              "scalar_literals": [], "dependencies": [0]}
    return {"sample_type": "synthetic_mechanism_fixture", "objects": objects, "nodes": [op, action]}


class MappingTests(unittest.TestCase):
    def test_legality_status_is_explicit(self):
        cfg = CONFIGS["A"]
        self.assertEqual(classify(cfg["hardware"], cfg["policy"])[0], "valid")
        self.assertEqual(classify({**cfg["hardware"], "cpu_cores": 0}, cfg["policy"])[0], "invalid")
        self.assertEqual(classify({**cfg["hardware"], "cpu_cores": 2}, cfg["policy"])[0], "unsupported")
        self.assertEqual(classify(cfg["hardware"], {**cfg["policy"], "extra_recomputation": True})[0], "unsupported")

    def test_tail_and_sram_lifetime(self):
        ir = synthetic_ir()
        a, b = (ChipletReplay(CONFIGS[name], [].append).lower(ir) for name in "AB")
        for metrics in (a, b):
            count = metrics["traffic_and_work"]
            self.assertEqual(count["npu_macs"], 129 * 130 * 518)
            self.assertEqual(count["d2d_message_payload_bytes"],
                             count["dma_read_payload_bytes"] + count["dma_write_payload_bytes"])
            self.assertEqual(metrics["final_bytes_by_pool"]["sram.0"], 0)
            self.assertEqual(metrics["final_bytes_by_pool"]["sram.1"], 0)
        self.assertEqual(a["traffic_and_work"]["gemm_blocks"], 6)
        self.assertEqual(b["traffic_and_work"]["gemm_blocks"], 4)
        self.assertGreater(a["traffic_and_work"]["d2d_message_payload_bytes"],
                           b["traffic_and_work"]["d2d_message_payload_bytes"])
        self.assertLessEqual(a["peak_bytes_by_pool"]["sram.0"], 491520)
        self.assertLessEqual(b["peak_bytes_by_pool"]["sram.0"], 655360)

    def test_capacity_counts_output_partial_sum_and_bias_once(self):
        spec = Gemm(1, 512, 512, 518, True)
        cfg = CONFIGS["A"]
        shape = next(blocks(spec, cfg["hardware"], cfg["policy"]))
        self.assertEqual(shape, (0, 0, 64, 0, 128))
        self.assertEqual(block_bytes(64, 128, 518, True), (132608, 265216, 512, 32768))
        with self.assertRaises(ValueError):
            next(blocks(spec, {**cfg["hardware"], "npu_sram_bytes_per_tile": 1024}, cfg["policy"]))

    def test_shared_fp32_partition_with_different_physical_blocks(self):
        spec = Gemm(1, 129, 130, 518, True)
        results = [arithmetic_layout(spec, item["hardware"], item["policy"])
                   for item in (CONFIGS["A"], CONFIGS["B"])]
        (count_a, subtiles_a), (count_b, subtiles_b) = results
        self.assertEqual((count_a, count_b), (6, 4))
        self.assertCountEqual(subtiles_a, subtiles_b)
        self.assertEqual(sum((m1 - m0) * (n1 - n0) for _, m0, m1, n0, n1 in subtiles_a), 129 * 130)

    def test_unknown_operator_is_unsupported(self):
        with self.assertRaises(LookupError):
            cpu_work({"name": "aten.unmodeled.default"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
