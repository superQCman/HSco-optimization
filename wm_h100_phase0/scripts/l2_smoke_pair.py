#!/usr/bin/env python3
"""Run the Cosmos paired smoke and, if requested, a six-scene pilot after it passes."""

import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deployment/bmk-l2-cosmos-worldcache"
RUNS = ROOT / "runs/bmk-l2-cosmos-worldcache"
ASSETS = ("diffusion", "vae", "text_encoder", "cosmos_guardrail", "qwen_text_guardrail", "siglip_video_guardrail")


def publish(state, **details):
    status = {"utc": datetime.now(timezone.utc).isoformat(), "state": state, **details}
    temporary = DEPLOY / "smoke_pipeline_status.json.phase0-tmp"
    temporary.write_text(json.dumps(status, indent=2) + "\n")
    temporary.replace(DEPLOY / "smoke_pipeline_status.json")
    print(json.dumps(status), flush=True)


def prerequisites():
    waiting = [key for key in ASSETS if json.loads((DEPLOY / f"asset_{key}.json").read_text())["status"] != "verified"]
    runtime_path = DEPLOY / "runtime_validation.json"
    runtime = json.loads(runtime_path.read_text()) if runtime_path.is_file() else {}
    if not runtime.get("cuda_bf16_flashattention_passed") or not runtime.get("torchinductor_cuda_compilation_passed"):
        waiting.append("runtime_validation")
    return waiting


def run_suite(suite, gpu, deadline):
    prior_wait = None
    for method in ("baseline", "worldcache"):
        label = f"{suite}-{method}"
        expected = RUNS / label / f"{suite}_validation.json"
        if expected.is_file() and json.loads(expected.read_text()).get("passed"):
            continue
        if expected.parent.exists():
            publish("prior_attempt_requires_review", suite=suite, method=method, path=str(expected.parent.relative_to(ROOT)))
            raise SystemExit(2)
        while time.monotonic() < deadline:
            waiting = prerequisites()
            if not waiting:
                resources = subprocess.run(["nvidia-smi", "-i", gpu, "--query-compute-apps=pid", "--format=csv,noheader"],
                                           capture_output=True, text=True, check=True)
                if not resources.stdout.strip():
                    break
                waiting = ["idle_h100"]
            if waiting != prior_wait:
                publish("waiting", suite=suite, requirements=waiting)
                prior_wait = waiting
            time.sleep(45)
        else:
            publish("wait_timed_out", suite=suite, requirements=prior_wait or [])
            raise SystemExit(2)
        publish("running", suite=suite, method=method)
        result = subprocess.run(["bash", "scripts/l2_run.sh", gpu, label, method, suite], cwd=ROOT, check=False)
        if result.returncode:
            publish(f"{suite}_failed", method=method, exit_status=result.returncode, evidence=str(expected.parent.relative_to(ROOT)))
            raise SystemExit(result.returncode)
    publish(f"paired_{suite}_passed", runs=[f"{suite}-baseline", f"{suite}-worldcache"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gpu", help="UUID of the same task GPU")
    parser.add_argument("--wait-minutes", type=int, default=720)
    parser.add_argument("--include-pilot", action="store_true")
    args = parser.parse_args()
    if args.wait_minutes <= 0:
        parser.error("The readiness wait must be positive")
    deadline = time.monotonic() + args.wait_minutes * 60
    try:
        run_suite("smoke", args.gpu, deadline)
        if args.include_pilot:
            run_suite("pilot", args.gpu, deadline)
            subprocess.run(["python3", "-B", "scripts/l2_pilot_analyze.py"], cwd=ROOT, check=True)
            publish("pilot_evidence_ready", formal_quality_status="pending_scoring_resources",
                    evidence="analysis/bmk-l2-cosmos-worldcache/pilot/summary.json")
    finally:
        for script in ("phase0_decisions.py", "phase0_budget.py"):
            result = subprocess.run(["python3", "-B", f"scripts/{script}"], cwd=ROOT, check=False)
            if result.returncode:
                print(f"Evidence aggregation {script} exited with {result.returncode}", flush=True)


if __name__ == "__main__":
    main()
