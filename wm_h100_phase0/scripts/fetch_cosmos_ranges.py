#!/usr/bin/env python3
"""Resume verified official Hub downloads across transient network failures."""

import argparse
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from huggingface_hub import hf_hub_download, hf_hub_url
from huggingface_hub.utils import build_hf_headers

from fetch_cosmos_assets import ASSETS, CACHE, DEPLOY, ROOT, save
from fetch_tdmpc2 import sha256


CHUNK = 16 * 1024 * 1024
MAX_WORKERS = 64
PARTS = CACHE / ".phase0-ranges"


def storage(record):
    return CACHE / ("models--" + record["repo"].replace("/", "--"))


def new_request(url, auth, offset, stop):
    request = urllib.request.Request(url, headers={"Range": f"bytes={offset}-{stop - 1}",
                                                   "Accept-Encoding": "identity"})
    for name, value in auth.items():
        request.add_unredirected_header(name, value)
    return request


def fetch_part(data, start, stop, auth):
    digest, size, url = data
    part = PARTS / digest / f"{start:012d}.part"
    for attempt in range(8):
        have = part.stat().st_size if part.exists() else 0
        offset = start + have
        if offset == stop:
            return part
        if offset > stop:
            raise ValueError(f"Invalid partial size for {digest[:12]} at {start}")
        try:
            with urllib.request.urlopen(new_request(url, auth, offset, stop), timeout=55) as response:
                expected = f"bytes {offset}-{stop - 1}/{size}"
                if response.status != 206 or response.headers.get("Content-Range") != expected:
                    raise ValueError(f"Range was not honored for {digest[:12]} at {offset}")
                with part.open("ab") as stream:
                    while start + stream.tell() < stop:
                        block = response.read(min(256 * 1024, stop - start - stream.tell()))
                        if not block:
                            break
                        stream.write(block)
                if part.stat().st_size == stop - start:
                    return part
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 404):
                raise RuntimeError(f"Official range access failed with HTTP {exc.code} for {digest[:12]}") from None
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(attempt + 1)
    raise RuntimeError(f"Incomplete range for {digest[:12]} bytes {start}-{stop - 1}; partial bytes retained")


def initial_prefix(digest, master, size):
    directory = PARTS / digest
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.glob("*.part")):
        return
    prefixes = [path for path in master.parent.glob(f"{digest}.*.incomplete")
                if CHUNK // 2 <= path.stat().st_size <= size]
    if not prefixes:
        return
    source = max(prefixes, key=lambda path: path.stat().st_size)
    with source.open("rb") as stream:
        for start in range(0, source.stat().st_size, CHUNK):
            data = stream.read(CHUNK)
            (directory / f"{start:012d}.part").write_bytes(data)
    print(f"{digest[:12]} resumed {source.stat().st_size} bytes from HF HTTPS staging", flush=True)


def assemble(digest, master, size, parts):
    temporary = master.with_suffix(".phase0-assembly")
    with temporary.open("wb") as output:
        for part in parts:
            with part.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    output.write(block)
    if temporary.stat().st_size != size or sha256(temporary) != digest:
        raise ValueError(f"Official SHA256 verification failed for {digest}")
    temporary.replace(master)
    print(f"{digest[:12]} verified {size} bytes", flush=True)


def link_blob(master, record, item):
    repository = storage(record)
    blob = repository / "blobs" / item["upstream_sha256"]
    blob.parent.mkdir(parents=True, exist_ok=True)
    if not blob.exists():
        os.link(master, blob)
    if not blob.samefile(master) and sha256(blob) != item["upstream_sha256"]:
        raise ValueError(f"Conflicting Hub cache blob for {item['upstream_sha256']}")
    pointer = repository / "snapshots" / record["commit"] / item["name"]
    pointer.parent.mkdir(parents=True, exist_ok=True)
    if not pointer.exists():
        pointer.symlink_to(os.path.relpath(blob, start=pointer.parent))
    if not pointer.samefile(blob):
        raise ValueError(f"Conflicting Hub cache pointer for {item['name']}")
    return pointer


def download_small(record, item):
    return Path(hf_hub_download(record["repo"], item["name"], revision=record["commit"], cache_dir=CACHE, token=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", nargs="+", choices=tuple(ASSETS), default=tuple(ASSETS))
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if not 1 <= args.workers <= MAX_WORKERS:
        parser.error(f"Use between 1 and {MAX_WORKERS} download workers")
    auth = build_hf_headers(token=True)
    records = {}
    by_hash = defaultdict(list)
    for key in args.assets:
        metadata = DEPLOY / f"asset_{key}.json"
        record = json.loads(metadata.read_text())
        if "commit" not in record or record["requested_revision"] != ASSETS[key][1]:
            raise ValueError(f"Verify the exact upstream metadata for {key} first")
        records[key] = record
        for item in record["files"]:
            relative = Path(item["name"])
            if relative.is_absolute() or not relative.parts or ".." in relative.parts:
                raise ValueError(f"Invalid Hub snapshot path for {key}")
            if (item["bytes"] or 0) >= CHUNK and item["upstream_sha256"]:
                by_hash[item["upstream_sha256"]].append((record, item))
    downloaded = {}
    selected = {}
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        small = {
            (key, item["name"]): executor.submit(download_small, record, item)
            for key, record in records.items() for item in record["files"]
            if item["upstream_sha256"] not in by_hash
        }
        for digest, variants in by_hash.items():
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("Invalid official SHA256")
            record, item = max(variants, key=lambda pair: pair[0]["repo"].startswith("google/"))
            size = item["bytes"]
            paths = [(storage(source) / "blobs" / digest) for source, _ in variants]
            existing = next((path for path in paths if path.is_file() and path.stat().st_size == size
                             and sha256(path) == digest), None)
            if existing is not None:
                downloaded[digest] = existing
                continue
            master = storage(record) / "blobs" / digest
            master.parent.mkdir(parents=True, exist_ok=True)
            initial_prefix(digest, master, size)
            url = hf_hub_url(record["repo"], item["name"], revision=record["commit"], endpoint="https://huggingface.co")
            selected[digest] = ((digest, size, url), master)

        chunks = defaultdict(dict)
        pending = {}
        for start in range(0, max((entry[0][1] for entry in selected.values()), default=0), CHUNK):
            for digest, (spec, _) in selected.items():
                size = spec[1]
                if start < size:
                    future = executor.submit(fetch_part, spec, start, min(start + CHUNK, size), auth)
                    chunks[digest][start] = future
                    pending[future] = digest
        complete = defaultdict(int)
        failures = defaultdict(list)
        for future in as_completed(pending):
            digest = pending[future]
            complete[digest] += 1
            if future.exception():
                failures[digest].append(future.exception())
                print(f"{digest[:12]} {type(future.exception()).__name__}: range incomplete", flush=True)
            if complete[digest] % 16 == 0:
                print(f"{digest[:12]} finished {complete[digest]}/{len(chunks[digest])} ranges", flush=True)
            if complete[digest] == len(chunks[digest]) and not failures[digest]:
                spec, master = selected[digest]
                assemble(digest, master, spec[1], [f.result() for _, f in sorted(chunks[digest].items())])
                downloaded[digest] = master

        for key, record in records.items():
            ready = True
            for item in record["files"]:
                digest = item["upstream_sha256"]
                try:
                    if digest in downloaded:
                        pointer = link_blob(downloaded[digest], record, item)
                        actual = digest
                    elif digest in by_hash:
                        raise ValueError("Required ranges are incomplete")
                    else:
                        pointer = small[(key, item["name"])].result()
                        actual = sha256(pointer)
                    if pointer.stat().st_size != item["bytes"] or digest and actual != digest:
                        raise ValueError("The cached bytes failed the official integrity check")
                    item["downloaded_sha256"] = actual
                except Exception as exc:
                    print(f"{key} {item['name']}: {type(exc).__name__}", flush=True)
                    ready = False
            if ready:
                snapshot = storage(record) / "snapshots" / record["commit"]
                if record["requested_revision"] == "main":
                    refs = storage(record) / "refs"
                    refs.mkdir(exist_ok=True)
                    save_ref = refs / "main.phase0-tmp"
                    save_ref.write_text(record["commit"])
                    save_ref.replace(refs / "main")
                record.update(status="verified", snapshot=str(snapshot.relative_to(ROOT)))
                print(f"{key} snapshot verified", flush=True)
            else:
                record.update(status="transfer_incomplete")
            save(DEPLOY / f"asset_{key}.json", record)
    if any(record["status"] != "verified" for record in records.values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
