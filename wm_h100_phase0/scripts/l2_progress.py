#!/usr/bin/env python3
"""Record download progress without exposing credentials or signed addresses."""

import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deployment/bmk-l2-cosmos-worldcache"
CACHE = ROOT / "checkpoints/hub"
PARTS = CACHE / ".phase0-ranges"


def main():
    required, received, downloaded = {}, {}, {}
    statuses = {}
    for manifest in sorted(DEPLOY.glob("asset_*.json")):
        asset = json.loads(manifest.read_text())
        repo = asset["repo"]
        statuses[asset["name"]] = asset["status"]
        folder = CACHE / ("models--" + repo.replace("/", "--"))
        for entry in asset.get("files", ()):
            digest = entry["upstream_sha256"]
            key = digest or f"{repo}/{entry['name']}"
            required[key] = entry["bytes"]
            local = folder / "snapshots" / asset["commit"] / entry["name"]
            blob = folder / "blobs" / digest if digest else local
            if local.is_file() and local.stat().st_size == entry["bytes"] or blob.is_file() and blob.stat().st_size == entry["bytes"]:
                downloaded[key] = entry["bytes"]
                received[key] = entry["bytes"]
            elif digest:
                staged = sum(part.stat().st_size for part in (PARTS / digest).glob("*.part"))
                received[key] = max(received.get(key, 0), min(staged, entry["bytes"]))
    snapshot = {
        "observed_utc": datetime.now(timezone.utc).isoformat(),
        "unique_required_weight_and_config_bytes": sum(required.values()),
        "unique_staged_or_cached_bytes": sum(received.values()),
        "unique_cached_expected_size_bytes": sum(downloaded.values()),
        "integrity_status_by_asset": statuses,
        "includes_incomplete_bytes": True,
        "counts_same_official_sha_once": True,
    }
    with (DEPLOY / "download_progress.jsonl").open("a") as output:
        output.write(json.dumps(snapshot) + "\n")
    print(json.dumps(snapshot, indent=2))


if __name__ == "__main__":
    main()
