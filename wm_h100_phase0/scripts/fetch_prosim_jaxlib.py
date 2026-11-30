#!/usr/bin/env python3
"""Recover the archived JAX library required by the Waymo release."""

import base64
import hashlib
import json
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fetch_tdmpc2 import fetch_part


ROOT = Path(__file__).resolve().parents[1]
NAME = "jaxlib-0.4.13-cp311-cp311-manylinux2014_x86_64.whl"
URL = f"https://storage.googleapis.com/jax-releases/nocuda/{NAME}"


def main():
    request = urllib.request.Request(URL, headers={"Range": "bytes=0-0"})
    with urllib.request.urlopen(request, timeout=40) as response:
        if response.status != 206 or not response.headers["Content-Range"].startswith("bytes 0-0/"):
            raise ValueError("The JAX release endpoint did not accept an exact byte range")
        length = int(response.headers["Content-Range"].split("/")[1])
        expected_md5 = next(entry.split("=", 1)[1] for entry in response.headers["X-Goog-Hash"].split(",")
                            if entry.strip().startswith("md5="))

    directory = ROOT / "deployment/bmk-l3-smart-prosim/wheelhouse"
    parts = directory / ".parts"
    parts.mkdir(parents=True, exist_ok=True)
    spec = {"task": "jaxlib", "url": URL, "size": length}
    chunk = 8 * 1024 * 1024
    staged = directory / (NAME + ".assembled")
    with ThreadPoolExecutor(max_workers=6) as pool, staged.open("wb") as stream:
        futures = [pool.submit(fetch_part, spec, start, min(length, start + chunk), parts / f"{start}.part")
                   for start in range(0, length, chunk)]
        for future in futures:
            with future.result().open("rb") as source:
                shutil.copyfileobj(source, stream)

    md5 = hashlib.md5()
    digest = hashlib.sha256()
    with staged.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            md5.update(block)
            digest.update(block)
    if staged.stat().st_size != length or base64.b64encode(md5.digest()).decode() != expected_md5:
        raise ValueError("The assembled wheel does not match the official object checksum")
    staged.replace(directory / NAME)
    record = {"source": URL, "bytes": length, "sha256": digest.hexdigest(), "upstream_md5_b64": expected_md5}
    (directory / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record), flush=True)


if __name__ == "__main__":
    main()
