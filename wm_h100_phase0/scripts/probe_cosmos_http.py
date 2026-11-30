#!/usr/bin/env python3
"""Check whether the authorized Hub HTTP download serves exact byte ranges."""

import json

import urllib.error
import urllib.request
from huggingface_hub import hf_hub_url
from huggingface_hub.utils import build_hf_headers

from fetch_cosmos_assets import ASSETS, DEPLOY


def main():
    results = {}
    auth = build_hf_headers(token=True)
    for key in ("diffusion", "vae"):
        repo, revision, filename = ASSETS[key]
        url = hf_hub_url(repo, filename, revision=revision, endpoint="https://huggingface.co")
        record = {"repo": repo, "revision": revision, "file": filename}
        request = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
        for header, value in auth.items():
            request.add_unredirected_header(header, value)
        try:
            with urllib.request.urlopen(request, timeout=35) as response:
                record.update(status=response.status, content_range=response.headers.get("Content-Range"),
                              content_length=response.headers.get("Content-Length"),
                              content_type=response.headers.get("Content-Type"))
                if response.status == 206 and (record["content_range"] or "").startswith("bytes 0-0/"):
                    record["received_probe_bytes"] = len(response.read(1))
        except (OSError, urllib.error.URLError) as exc:
            record.update(error_type=type(exc).__name__, status=getattr(exc, "code", None))
        results[key] = record
    (DEPLOY / "authenticated_http_range_probe.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
