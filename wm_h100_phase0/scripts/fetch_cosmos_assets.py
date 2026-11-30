#!/usr/bin/env python3
"""Use the existing authorized Hub login and pin the inference assets in a local cache."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from huggingface_hub import HfApi, get_hf_file_metadata, hf_hub_download, hf_hub_url, snapshot_download

from fetch_tdmpc2 import sha256


ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deployment/bmk-l2-cosmos-worldcache"
CACHE = ROOT / "checkpoints/hub"
ASSETS = {
    "diffusion": ("nvidia/Cosmos-Predict2.5-2B", "15a82a2ec231bc318692aa0456a36537c806e7d4",
                  "base/post-trained/81edfebe-bd6a-4039-8c1d-737df1a790bf_ema_bf16.pt"),
    # NVIDIA fixed this exact Wan2.1/vae registry entry in upstream 57f4022.
    "vae": ("nvidia/Cosmos-Predict2.5-2B", "f176dc95b4a70f53ce01c4b302851595e7322b00", "tokenizer.pth"),
    "text_encoder": ("nvidia/Cosmos-Reason1-7B", "3210bec0495fdc7a8d3dbb8d58da5711eab4b423", None),
    "cosmos_guardrail": ("nvidia/Cosmos-Guardrail1", "d6d4bfa899a71454a700907664f3e88f503950cf", None),
    "qwen_text_guardrail": ("Qwen/Qwen3Guard-Gen-0.6B", "main", None),
    "siglip_video_guardrail": ("google/siglip-so400m-patch14-384", "main", None),
}


def save(path, record):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def select_files(key, files, exact):
    if exact:
        return [item for item in files if item.rfilename == exact]
    if key == "cosmos_guardrail":
        return files
    has_safetensors = any(item.rfilename.endswith(".safetensors") for item in files)
    skip_suffixes = (".h5", ".msgpack", ".tflite", ".onnx", ".gguf") + ((".bin", ".bin.index.json") if has_safetensors else ())
    return [item for item in files if not item.rfilename.startswith(("original/", "onnx/"))
            and not item.rfilename.endswith(skip_suffixes)]


def obtain(key, download):
    repo, revision, filename = ASSETS[key]
    result = {"name": key, "repo": repo, "requested_revision": revision, "status": "pending"}
    path = DEPLOY / f"asset_{key}.json"
    try:
        info = HfApi().model_info(repo, revision=revision, files_metadata=True, token=True, timeout=45)
        files = select_files(key, info.siblings, filename)
        if not files:
            raise ValueError("The required pinned metadata returned no files")
        source_hashes = {item.rfilename: (getattr(item.lfs, "sha256", None) if item.lfs else None) for item in files}
        sample = max(files, key=lambda item: item.size or 0)
        metadata = get_hf_file_metadata(hf_hub_url(repo, sample.rfilename, revision=info.sha), token=True, timeout=45)
        if metadata.commit_hash != info.sha:
            raise ValueError("The official file metadata resolved to a different revision")
        result.update(status="access_verified", commit=info.sha,
                      size_bytes=sum(item.size or 0 for item in files),
                      files=[{"name": item.rfilename, "bytes": item.size, "upstream_sha256": source_hashes[item.rfilename]}
                             for item in files])
        save(path, result)
        print(f"{key}: access verified for {len(files)} files, {result['size_bytes']} bytes", flush=True)
        if not download:
            return result

        if filename:
            local = Path(hf_hub_download(repo, filename, revision=info.sha, cache_dir=CACHE, token=True))
            snapshot = local.parents[len(Path(filename).parts) - 1]
        else:
            snapshot = Path(snapshot_download(repo, revision=revision, allow_patterns=[item.rfilename for item in files],
                                              cache_dir=CACHE, max_workers=4, token=True))
        if snapshot.name != info.sha:
            raise ValueError("Cached snapshot differs from the pinned metadata")
        for item in result["files"]:
            local = snapshot / item["name"]
            if item["bytes"] is not None and local.stat().st_size != item["bytes"]:
                raise ValueError(f"Incomplete file {item['name']}")
            actual = sha256(local)
            if item["upstream_sha256"] and actual != item["upstream_sha256"]:
                raise ValueError(f"Hub SHA256 mismatch for {item['name']}")
            item["downloaded_sha256"] = actual
        result.update(status="verified", snapshot=str(snapshot.relative_to(ROOT)))
        print(f"{key}: download and integrity checks complete", flush=True)
    except Exception as exc:
        response = getattr(exc, "response", None)
        result["status"] = "blocked" if getattr(response, "status_code", None) in {401, 403} else "error"
        result["error_type"] = type(exc).__name__
        result["http_status"] = getattr(response, "status_code", None)
        if isinstance(exc, ValueError):
            result["detail"] = str(exc)
        print(f"{key}: {result['status']} ({result['error_type']}, HTTP {result['http_status']})", flush=True)
    save(path, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--assets", nargs="+", choices=tuple(ASSETS), default=tuple(ASSETS))
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda key: obtain(key, args.download), args.assets))
    if any(item["status"] in ("blocked", "error") for item in results):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
