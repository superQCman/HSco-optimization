"""Independently bind the raw paired qualification to the dispatcher trace."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

from signatures import rollout_bytes, rollout_digest, update_operator

RUN = Path(__file__).resolve().parents[1]
PARENT = RUN.parent / "20261126-wm-chiplet-p0-p3"
BRANCH = ("step", "path", "reason", "cursor_before", "plan_before", "plan_step", "cursor_after",
          "deviation", "sensitivity", "threshold")
FIELDS = ("observation", "action", "reward", "next_observation")


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compare_window(source, candidate, quality):
    assert source["initial_state"] == candidate["initial_state"]
    for left, right in zip(source["steps"], candidate["steps"]):
        assert all(left[key] == right[key] for key in BRANCH), left["step"]
        assert left["reference_checks"] == right["reference_checks"], left["step"]
        for key in FIELDS:
            a, b = left[key], right[key]
            if not isinstance(a, list):
                a, b = [a], [b]
            assert len(a) == len(b)
            assert all(math.isfinite(x) and math.isfinite(y) and
                       abs(x - y) <= quality["rollout_atol"] + quality["rollout_rtol"] * abs(y)
                       for x, y in zip(a, b)), (left["step"], key)


def qualify(raw):
    scenario = load(RUN / "configs/TD_SCENARIO.json")
    capture = load(raw / "trace.json")
    pass_a = load(raw / "t0.json")
    pass_b = load(raw / "B_rollout.json")
    pair = load(raw / "paired.json")
    gate = load(raw / "equivalence.json")
    steps = scenario["steps"]
    assert pair["pass"] and pair["bitwise_rollout_match"]
    assert all(len(result["steps"]) == steps and [s["step"] for s in result["steps"]] == list(range(steps))
               for result in (capture, pass_a, pass_b))
    assert rollout_bytes(capture["steps"]) == rollout_bytes(pass_a["steps"])
    signatures = [hashlib.sha256() for _ in range(steps)]
    counts = [0] * steps
    operators_total = 0
    with (raw / "aten_calls.jsonl").open() as file:
        for idx, line in enumerate(file):
            op = json.loads(line)
            assert op["event_id"] == idx and 0 <= op["logical_step"] < steps
            if not op["name"].startswith("aten."):
                continue
            step = op["logical_step"]
            update_operator(signatures[step], op["name"], op["inputs"], op["outputs"], op["scalars"], op["index_lists"])
            counts[step] += 1
            operators_total += 1
    for i, step in enumerate(capture["steps"]):
        checks = step["reference_checks"]
        assert signatures[i].hexdigest() == checks["operator_sha256"], i
        assert counts[i] == checks["aten_calls"], i
    for name, candidate, basename in (("A", pass_a, "t0.json"), ("B", pass_b, "B_rollout.json")):
        proof = gate[name]
        compare_window(capture, candidate, scenario["quality"])
        assert proof["pass"] and proof["passed_all_local_gemm_checks"] and proof["passed_capture_control"]
        assert not proof["gemms_out_of_tolerance"]
        assert proof["compared_rollout_sha256"] == rollout_digest(candidate["steps"])
        assert proof["base_rollout_sha256"] == rollout_digest(capture["steps"])
        assert proof["candidate_rollout_file"] == basename and proof["candidate_rollout_sha256"] == sha(raw / basename)
        assert proof["captured_source_sha256"] == sha(raw / "trace.json")
        assert proof["effective_config_hash"] == load(RUN / f"configs/effective_{name}.json")["effective_config_hash"]
    assert gate["A"]["arithmetic_subtile_count"] == gate["B"]["arithmetic_subtile_count"]
    assert gate["A"]["gemm_comparisons"] == gate["B"]["gemm_comparisons"]
    assert gate["A"]["macro_block_count"] != gate["B"]["macro_block_count"]
    historical = load(PARENT / "raw/P3/tiled_reference/A_rollout.json")
    n = len(historical["steps"])
    report = {
        "status": "passed", "capture_raw_source_sha256": sha(raw / "trace.json"),
        "paired_evidence_sha256": sha(raw / "equivalence.json"),
        "rollout_sha256": rollout_digest(capture["steps"]), "steps": steps,
        "all_three_bitwise_match": rollout_bytes(capture["steps"]) == rollout_bytes(pass_b["steps"]),
        "all_three_operator_signatures_and_controller_states_match": True,
        "raw_operator_signatures_verified": True, "aten_calls": operators_total,
        "replan_steps": [x["step"] for x in capture["steps"] if x["path"] == "replan"],
        "reuse_steps": [x["step"] for x in capture["steps"] if x["path"] == "reuse"],
        "paths": dict(Counter(step["reason"] for step in capture["steps"])),
        "matches_parent_tiled_A_value_prefix": rollout_bytes(capture["steps"][:n]) == rollout_bytes(historical["steps"]),
        "historical_prefix_steps": n,
    }
    destination = RUN / "raw/P2/td_capture"
    if destination.exists():
        raise FileExistsError(destination)
    with (raw / "qualification.json").open("x") as file:
        json.dump(report, file, indent=2)
        file.write("\n")
    raw.rename(destination)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("attempt", choices=("attempt_01", "attempt_02"))
    args = parser.parse_args()
    qualify(RUN / "raw/P2" / args.attempt)
