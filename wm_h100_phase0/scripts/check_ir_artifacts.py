#!/usr/bin/env python3
"""Index validation present in the captured logical IRs."""

import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main():
    benchmarks = Counter()
    missing, invalid, verified = [], [], []
    for folder in sorted((ROOT / "runs").glob("**/logical_ir")):
        if not folder.is_dir():
            continue
        expected = folder / "ir_validation.json"
        identity = folder / "manifest.json"
        if not expected.is_file() or not identity.is_file():
            missing.append(str(folder.relative_to(ROOT)))
            continue
        manifest = json.loads(identity.read_text())
        validation = json.loads(expected.read_text())
        artifact = {"path": str(expected.relative_to(ROOT)), "benchmark": manifest["bmk"],
                    "logical_signature": manifest["logical_signature"], "coverage": manifest.get("coverage")}
        if not validation.get("checks") or not all(validation["checks"].values()):
            invalid.append(artifact)
            continue
        verified.append(artifact)
        benchmarks[manifest["bmk"]] += 1
    summary = {"validated_manifest_counts": dict(benchmarks), "no_complete_trace": missing,
               "invalid_validation": invalid, "verified_manifest_paths": verified,
               "coverage": "Each per-trace check applies to recorded logical scope. Some operator orders and data dependencies are opaque."}
    (ROOT / "analysis/ir_validation.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"validated_manifest_counts": dict(benchmarks), "incomplete": len(missing), "invalid": len(invalid)}))
    if invalid:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
