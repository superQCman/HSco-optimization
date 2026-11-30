"""Pin this follow-up's workload window and common FP32 rule before any rerun."""
import json
from pathlib import Path

run = Path(__file__).resolve().parents[1]
parent = run.parent / "20261126-wm-chiplet-p0-p3"
configs = run / "configs"


def read(path):
    return json.loads(path.read_bytes())


def save(path, content):
    with path.open("x") as f:
        json.dump(content, f, indent=2, ensure_ascii=False)
        f.write("\n")


budget = read(configs / "BUDGET_LOCK.json")
case = read(parent / "configs/TD_SCENARIO.json")
assert case["scene_id"] == budget["P2"]["scene_id"] and budget["P2"]["window_steps"]["first"] == 0
case["steps"] = budget["P2"]["window_steps"]["past_last"]
case["reference_device"] = "single local H100 in pinned container; paired tiled eager FP32; TF32 disabled"
case["reference_arithmetic"] = {
    "id": "profile-A-row-partition-full-K-fp32",
    "rule": "Both candidates execute the canonical A arithmetic subtiles within each candidate's physical SRAM block. Each output uses the full K and original bias; physical blocks never split the canonical row partition.",
    "capture_profile": "A",
    "candidate_profiles": ["A", "B"],
}
case["timing_window"] = (
    f"Controller admission at post-reset observation 0 through completion of action {case['steps'] - 1}. "
    "Observation readiness after previous action. MuJoCo execution and gap, model initialization, "
    "instrumentation, and startup excluded from target."
)
save(configs / "TD_SCENARIO.json", case)
profiles = read(parent / "configs/event_profiles.json")
profiles["policy"]["functional_arithmetic"] = {
    "id": case["reference_arithmetic"]["id"],
    "canonical_sram_bytes_per_tile": profiles["profiles"]["A"]["npu_sram_bytes_per_tile"],
}
save(configs / "event_profiles.json", profiles)
manifest = read(parent / "manifest.json")
save(run / "manifest.json", {
    "schema_version": "1.0", "run_id": run.name, "date": "2026-11-27", "timezone": "Asia/Shanghai",
    "workspace": str(run.parents[1]), "parent_run": str(parent),
    "task_pack_sha256": manifest["task_pack_sha256"], "source_git": manifest["git"],
    "td_source": manifest["td_source"], "phases": ["P0", "P1", "P2", "P3"],
    "source_fingerprint": "environment/td_source.sha256", "budget_lock": "configs/BUDGET_LOCK.json",
    "scenario": "configs/TD_SCENARIO.json", "requested_use": "P3 closed-loop functional qualification and event replay",
})
