#!/usr/bin/env python3
"""Stage the author's verified NLTK corpora in an owner-writable directory."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
DEPLOYMENT = ROOT / "deployment/bmk-l2-cosmos-worldcache"
DATA = ROOT / ".cache/worldcache/guardrail-nltk"
CORPORA = {
    "corpora/wordnet.zip": "wordnet",
    "tokenizers/punkt_tab.zip": "punkt_tab",
}


def extract_corpus(archive, destination, corpus):
    with ZipFile(archive) as bundle:
        for member in bundle.infolist():
            relative = PurePosixPath(member.filename)
            if (relative.is_absolute() or not relative.parts or relative.parts[0] != corpus
                    or ".." in relative.parts or stat.S_ISLNK(member.external_attr >> 16)):
                raise ValueError(f"Invalid member in official archive {archive.name}")
            path = destination.joinpath(*relative.parts)
            if member.is_dir():
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(member) as source, path.open("xb") as output:
                    shutil.copyfileobj(source, output)


def main():
    record = json.loads((DEPLOYMENT / "asset_cosmos_guardrail.json").read_text())
    if record["status"] != "verified":
        raise ValueError("The Cosmos Guardrail snapshot must pass its official integrity checks")
    inventory = {item["name"]: item["upstream_sha256"] for item in record["files"]}
    prefix = "blocklist/nltk_data/"
    expected = {name: inventory[prefix + name] for name in CORPORA}
    marker = DATA / "verified_archives.json"
    if DATA.exists():
        if not (marker.is_file() and json.loads(marker.read_text()) == expected):
            raise ValueError(f"Unexpected corpus contents at {DATA}")
        return

    source = ROOT / record["snapshot"] / prefix
    DATA.parent.mkdir(parents=True, exist_ok=True)
    previous_umask = os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(prefix=".guardrail-nltk-", dir=DATA.parent) as working:
            staged = Path(working) / "data"
            staged.mkdir()
            for name, corpus in CORPORA.items():
                archive = source / name
                if hashlib.sha256(archive.read_bytes()).hexdigest() != expected[name]:
                    raise ValueError(f"Official SHA-256 mismatch for {name}")
                extract_corpus(archive, staged / Path(name).parent, corpus)
            (staged / marker.name).write_text(json.dumps(expected, indent=2) + "\n")
            staged.rename(DATA)
    finally:
        os.umask(previous_umask)


if __name__ == "__main__":
    main()
