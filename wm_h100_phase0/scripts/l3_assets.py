#!/usr/bin/env python3
"""Verify the public SMART release listings and the ProSim demo's download type."""

import argparse
import hashlib
import json
import shutil
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fetch_tdmpc2 import fetch_part


ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT.parent.parent / "HSco-optimization/wm_h100_phase0/sources/ProSim_attachment/ProSim-main"
RELEASES = "https://api.github.com/repos/rainmaker22/SMART/releases"
DRIVE_ID = "1d_SyBGC8Ru-8Iw8c_JKvJ7PXZ96kGm7F"
DEMO_VIEW = f"https://drive.google.com/file/d/{DRIVE_ID}/view?usp=sharing"
DEMO_DOWNLOAD = f"https://drive.google.com/uc?export=download&id={DRIVE_ID}"
DEMO_CONFIRMED = f"https://drive.usercontent.google.com/download?id={DRIVE_ID}&export=download&confirm=t"


def probe(url):
    try:
        request = urllib.request.Request(url, headers={"Range": "bytes=0-1023"})
        with urllib.request.urlopen(request, timeout=25) as response:
            info = {"source": url, "status": response.status,
                    "content_type": response.headers.get_content_type(),
                    "content_range": response.headers.get("Content-Range"),
                    "content_disposition": response.headers.get("Content-Disposition")}
            # Record only markers, never Drive HTML or redirect parameters.
            sample = response.read(8192)
            text = sample.lower()
            info["sign_in_prompt"] = b"accounts.google.com" in text and b"sign in" in text
            info["virus_scan_confirmation"] = b"virus scan" in text or b"download-form" in text
            info["checkpoint_zip_header"] = sample.startswith(b"PK\x03\x04")
            return info
    except (urllib.error.URLError, TimeoutError) as exc:
        return {"source": url, "status": getattr(exc, "code", None), "error": str(exc)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch-demo", action="store_true")
    parser.add_argument("--parallel", action="store_true")
    args = parser.parse_args()
    release_probe = {"source": RELEASES}
    try:
        with urllib.request.urlopen(RELEASES, timeout=25) as response:
            releases = json.load(response)
            release_probe.update(status=response.status, asset_names=[
                asset["name"] for item in releases for asset in item.get("assets", [])
            ], count=len(releases))
    except (urllib.error.URLError, TimeoutError) as exc:
        release_probe.update(status=getattr(exc, "code", None), error=str(exc))
    scenes = sorted(p.name for p in (OLD / "demo_dataset/trajdata_cache/waymo_train").glob("scene_*")
                    if p.is_dir())
    download_probe = probe(DEMO_DOWNLOAD)
    result = {"smart_releases": release_probe, "prosim": {
        "public_view": probe(DEMO_VIEW), "public_download": download_probe,
        "public_download_after_virus_scan_notice": probe(DEMO_CONFIRMED)
        if download_probe.get("virus_scan_confirmation") and not download_probe.get("sign_in_prompt") else None,
        "local_author_demo_scene_ids": scenes, "demo_split": "waymo_train (author demo subset)",
        "raw_waymo_source_present": (OLD / "demo_dataset/waymo_source").is_dir(),
    }}
    out = ROOT / "deployment/bmk-l3-smart-prosim/asset_probe_v2.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    authorized_download = result["prosim"]["public_download_after_virus_scan_notice"]
    if not (args.fetch_demo and authorized_download and authorized_download.get("checkpoint_zip_header")):
        return
    asset = ROOT / "checkpoints/prosim/prosim_demo_model.ckpt"
    asset.parent.mkdir(parents=True, exist_ok=True)
    partial = asset.with_suffix(".assembled" if args.parallel else ".partial")
    digest = hashlib.sha256()
    received = 0
    size = int(authorized_download["content_range"].rsplit("/", 1)[1])
    if args.parallel:
        parts = asset.parent / ".parts"
        parts.mkdir(exist_ok=True)
        spec = {"task": "ProSim", "url": DEMO_CONFIRMED, "size": size}
        chunk_size = 8 * 1024 * 1024
        with ThreadPoolExecutor(max_workers=8) as pool, partial.open("wb") as stream:
            futures = [pool.submit(fetch_part, spec, start, min(size, start + chunk_size),
                                   parts / f"{start}.part") for start in range(0, size, chunk_size)]
            for future in futures:
                with future.result().open("rb") as part:
                    shutil.copyfileobj(part, stream)
    else:
        with urllib.request.urlopen(DEMO_CONFIRMED, timeout=60) as response:
            if response.headers.get_content_type() == "text/html":
                raise ValueError("Google Drive returned a page in place of the published checkpoint")
            with partial.open("wb") as stream:
                shutil.copyfileobj(response, stream, length=1024 * 1024)
    with partial.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            if received == 0 and not chunk.startswith(b"PK\x03\x04"):
                raise ValueError("ProSim checkpoint archive header did not match the probe")
            received += len(chunk)
            digest.update(chunk)
    if not received or (size and received != int(size)):
        raise ValueError(f"Incomplete ProSim checkpoint received: {received}/{size}")
    partial.replace(asset)
    out.with_name("checkpoint_manifest.json").write_text(json.dumps({
        "source": DEMO_VIEW, "sha256": digest.hexdigest(), "bytes": received,
        "file": str(asset.relative_to(ROOT)), "upstream_digest": None,
    }, indent=2) + "\n")
    print(f"Stored {asset.name} with SHA256 {digest.hexdigest()}", flush=True)


if __name__ == "__main__":
    main()
