#!/usr/bin/env python3
"""Fetch only the three pinned public TD-MPC2 releases with checksum verification."""

import hashlib
import json
import re
import shutil
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPO = "nicklashansen/tdmpc2"
REVISION = "8fb2a82efb3bae96941da440128fe1332e4394fd"
TASKS = ("walker-walk", "cheetah-run", "finger-spin")
CHUNK = 4 * 1024 * 1024


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_part(asset, start, stop, part):
    for attempt in range(4):
        have = part.stat().st_size if part.exists() else 0
        offset = start + have
        if offset == stop:
            return part
        if offset > stop:
            raise ValueError(f"Oversized download part {part.name}")
        expected = f"bytes {offset}-{stop - 1}/{asset['size']}"
        request = urllib.request.Request(asset["url"], headers={"Range": f"bytes={offset}-{stop - 1}"})
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                actual = response.headers.get("Content-Range", "")
                if response.status != 206 or actual != expected:
                    raise ValueError(f"Expected {expected}, got HTTP {response.status} {actual}")
                with part.open("ab") as stream:
                    shutil.copyfileobj(response, stream, length=128 * 1024)
            if part.stat().st_size == stop - start:
                print(f"{asset['task']} bytes {start}-{stop - 1} received", flush=True)
                return part
        except OSError as exc:
            print(f"{asset['task']} bytes {offset}-{stop - 1} attempt {attempt + 1}: {exc}", flush=True)
        time.sleep(attempt + 1)
    raise RuntimeError(f"Could not fetch {asset['task']} bytes {start}-{stop - 1}")


def main():
    api = f"https://huggingface.co/api/models/{REPO}/tree/{REVISION}/dmcontrol?expand=false&limit=1000"
    with urllib.request.urlopen(api, timeout=30) as response:
        entries = {item["path"]: item for item in json.load(response)}
    target = ROOT / "checkpoints/tdmpc2"
    deploy = ROOT / "deployment/bmk-l1-tdmpc2-adarep"
    partial = target / ".parts"
    partial.mkdir(parents=True, exist_ok=True)
    assets = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        downloads = []
        for task in TASKS:
            name = f"{task}-1.pt"
            path = f"dmcontrol/{name}"
            metadata = entries[path]
            checksum = metadata["lfs"]["oid"]
            if not re.fullmatch(r"[0-9a-f]{64}", checksum) or metadata["lfs"]["size"] != metadata["size"]:
                raise ValueError(f"Invalid release metadata for {path}")
            asset = {"task": task, "filename": name, "revision": REVISION,
                     "url": f"https://huggingface.co/{REPO}/resolve/{REVISION}/{path}",
                     "size": metadata["size"], "sha256": checksum, "license": "MIT"}
            assets.append(asset)
            final = target / name
            if final.exists() and final.stat().st_size == asset["size"] and sha256(final) == checksum:
                continue
            futures = [pool.submit(fetch_part, asset, start, min(asset["size"], start + CHUNK),
                                   partial / f"{name}.{start}.part")
                       for start in range(0, asset["size"], CHUNK)]
            downloads.append((asset, final, futures))

        for asset, final, futures in downloads:
            staging = final.with_suffix(".assembled")
            with staging.open("wb") as stream:
                for future in futures:
                    with future.result().open("rb") as part:
                        shutil.copyfileobj(part, stream)
            if staging.stat().st_size != asset["size"] or sha256(staging) != asset["sha256"]:
                raise ValueError(f"Release integrity check failed for {final.name}")
            staging.replace(final)
            print(f"Verified {final.name}: {asset['sha256']}", flush=True)

    (deploy / "checkpoint_manifest.json").write_text(json.dumps(assets, indent=2) + "\n")
    (deploy / "CHECKPOINT_SHA256SUMS").write_text("".join(
        f"{item['sha256']}  checkpoints/tdmpc2/{item['filename']}\n" for item in assets
    ))


if __name__ == "__main__":
    main()
