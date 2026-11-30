#!/usr/bin/env python3
"""Write a portable checksum manifest for stable Phase 0 evidence."""

from pathlib import Path

from fetch_tdmpc2 import sha256


ROOT = Path(__file__).resolve().parents[1]
TREES = ("specification", "platform", "deployment", "scripts", "analysis", "figures", "runs")
ROOT_FILES = ("PHASE0_REPORT.md", "BENCHMARK_DECISION.csv", "budget.csv", "protocol_frozen.json")
LIVE_DEPLOYMENT = {"verified_resumable_download.log", "download_progress.jsonl", "smoke_pipeline_status.json",
                   "torch_locked_ranges.log"}


def include(path):
    if not path.is_file() or path.is_symlink() or any(part in {"tmp", "__pycache__", ".parts", ".natten-parts", ".transformer_engine-parts"}
                                                     for part in path.relative_to(ROOT).parts):
        return False
    if path.suffix.lower() in (".whl", ".assembled", ".part", ".incomplete", ".tmp", ".phase0-tmp"):
        return False
    return path.name not in LIVE_DEPLOYMENT and not (
        path.parent.name == "bmk-l2-cosmos-worldcache" and path.name.startswith("asset_")
    )


def main():
    names = sorted(path for root in TREES for path in (ROOT / root).rglob("*") if include(path))
    names.extend(ROOT / name for name in ROOT_FILES)
    with (ROOT / "SHA256SUMS").open("w") as stream:
        for path in sorted(names):
            stream.write(f"{sha256(path)}  {path.relative_to(ROOT)}\n")
    print(f"Checksums written for {len(names)} stable evidence files")


if __name__ == "__main__":
    main()
