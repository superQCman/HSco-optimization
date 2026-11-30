#!/usr/bin/env python3
"""Assemble pinned NVIDIA CUDA 12.8 wheels from verified byte ranges."""

import argparse
import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

from fetch_tdmpc2 import fetch_part, sha256


ROOT = Path(__file__).resolve().parents[1]
NAME = "flash_attn-2.7.3+cu128.torch27-cp310-cp310-linux_x86_64.whl"
URL = ("https://github.com/nvidia-cosmos/cosmos-dependencies/releases/download/v1.2.0/"
       "flash_attn-2.7.3%2Bcu128.torch27-cp310-cp310-linux_x86_64.whl")
SHA = "88c104eb74fa84ed1993c2e9db4e1987269080927d3b04ed9bfdb937a71e9f4a"
SIZE = 500487962
NATTEN = ("natten-0.21.0+cu128.torch27-cp310-cp310-linux_x86_64.whl",
          "https://github.com/nvidia-cosmos/cosmos-dependencies/releases/download/v1.2.0/"
          "natten-0.21.0%2Bcu128.torch27-cp310-cp310-linux_x86_64.whl",
          "bbfc51cf240e67f8ba9fe1acaa62ec451d2875190dd81b72eb28ae73dbaaaeef",
          362400879)
TRANSFORMER_ENGINE = ("transformer_engine-2.2+cu128.torch27-cp310-cp310-linux_x86_64.whl",
                      "https://github.com/nvidia-cosmos/cosmos-dependencies/releases/download/v1.2.0/"
                      "transformer_engine-2.2%2Bcu128.torch27-cp310-cp310-linux_x86_64.whl",
                      "fc79fef4a1bbd912f9064e28faeef30b0dba0cbf1f9e2f6647f7b4a5a7abc1e6",
                      295053959)


def pinned_runtime(name):
    lock = ROOT / "deployment/bmk-l2-cosmos-worldcache/uv.lock"
    section = next((section for section in lock.read_text().split("[[package]]")
                    if section.strip().startswith(f'name = "{name}"\n')), None)
    if section is None:
        raise ValueError(f"The CUDA lock does not contain {name}")
    match = re.search(r'url = "(https://download\.pytorch\.org/[^\"]+-cp310-[^\"]+x86_64\.whl)", hash = "sha256:([0-9a-f]{64})"', section)
    if match is None:
        raise ValueError(f"No pinned official Python 3.10 wheel for {name}")
    url, digest = match.groups()
    request = Request(url, headers={"Range": "bytes=0-0", "Accept-Encoding": "identity"})
    with urlopen(request, timeout=40) as response:
        length = re.fullmatch(r"bytes 0-0/(\d+)", response.headers.get("Content-Range", ""))
        if response.status != 206 or length is None or len(response.read(1)) != 1:
            raise ValueError(f"The official wheel server did not provide a valid byte range for {name}")
    filename = unquote(urlsplit(url).path.rsplit("/", 1)[1])
    return filename, url, digest, int(length[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--natten", action="store_true")
    selection.add_argument("--transformer-engine", action="store_true")
    selection.add_argument("--locked-runtime", choices=("torch", "triton"))
    args = parser.parse_args()
    if args.natten:
        wheel, task, prefix = NATTEN, "NVIDIA NATTEN", "natten_"
    elif args.transformer_engine:
        wheel, task, prefix = TRANSFORMER_ENGINE, "NVIDIA Transformer Engine", "transformer_engine_"
    elif args.locked_runtime:
        wheel, task, prefix = pinned_runtime(args.locked_runtime), f"Locked {args.locked_runtime}", f"{args.locked_runtime}_"
    else:
        wheel, task, prefix = (NAME, URL, SHA, SIZE), "NVIDIA FlashAttention", ""
    name, url, digest, size = wheel
    output = ROOT / "deployment/bmk-l2-cosmos-worldcache/wheelhouse"
    parts = output / (f".{prefix[:-1]}-parts" if prefix else ".parts")
    parts.mkdir(parents=True, exist_ok=True)
    target = output / name
    if not (target.is_file() and target.stat().st_size == size and sha256(target) == digest):
        staged = target.with_suffix(".assembled")
        spec = {"task": task, "url": url, "size": size}
        chunk = (4 if args.locked_runtime else 16) * 1024 * 1024
        with ThreadPoolExecutor(max_workers=8) as executor, staged.open("wb") as stream:
            future_parts = [executor.submit(fetch_part, spec, start, min(start + chunk, size), parts / f"{start}.part")
                            for start in range(0, size, chunk)]
            for future in future_parts:
                with future.result().open("rb") as source:
                    shutil.copyfileobj(source, stream)
        if staged.stat().st_size != size or sha256(staged) != digest:
            raise ValueError("The wheel failed its pinned upstream SHA256")
        staged.replace(target)
    record = {"url": url, "bytes": size, "sha256": digest, "filename": name}
    (output / f"{prefix}manifest.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record), flush=True)


if __name__ == "__main__":
    main()
