#!/usr/bin/env python3
"""Stage the six pinned public PAI-Bench-G pilot images, prompts, and questions."""

import hashlib
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from fetch_tdmpc2 import sha256
from l2_pai_sample_plan import DATA, ROOT


def stage(plan, entry, path):
    if path.is_file():
        payload = path.read_bytes()
    else:
        resource = quote(entry["name"])
        address = f"https://huggingface.co/datasets/{plan['dataset']}/resolve/{plan['commit']}/{resource}"
        request = Request(address, headers={"Accept-Encoding": "identity"})
        for attempt in range(4):
            try:
                with urlopen(request, timeout=35) as response:
                    payload = response.read(entry["bytes"] + 1)
                break
            except (URLError, TimeoutError) as exc:
                retryable = not isinstance(exc, HTTPError) or exc.code in (408, 429, 500, 502, 503, 504)
                if attempt == 3 or not retryable:
                    raise
                time.sleep(2 ** attempt)
    checksum = hashlib.sha256(payload).hexdigest()
    if len(payload) != entry["bytes"] or entry["sha256"] and checksum != entry["sha256"]:
        raise ValueError(f"The pinned official input did not pass integrity checks: {entry['name']}")
    if path.suffix == ".jpg" and not payload.startswith(b"\xff\xd8\xff"):
        raise ValueError(f"The input is not a complete JPEG: {entry['name']}")
    if path.suffix == ".json" and not json.loads(payload):
        raise ValueError(f"Questions missing in {entry['name']}")
    if not path.exists():
        temporary = path.with_suffix(path.suffix + ".phase0-tmp")
        temporary.write_bytes(payload)
        temporary.replace(path)
    return {"pinned_source_path": entry["name"], "local": str(path.relative_to(ROOT)),
            "bytes": len(payload), "sha256": checksum}


def main():
    plan = json.loads((DATA / "input_candidate_manifest.json").read_text())
    metadata = DATA / "cosmos_predict2_bench_full_info.json"
    if sha256(metadata) != plan["metadata_sha256"]:
        raise ValueError("The pinned PAI-Bench-G metadata changed")
    catalog = {row["video_id"]: row for row in json.loads(metadata.read_text())}
    dst = DATA / "pilot"
    samples = []
    for entry in plan["selected"]:
        if entry["phase"] != "pilot":
            continue
        name = entry["video_id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("Unexpected PAI-Bench-G input identifier")
        folder = dst / name
        folder.mkdir(parents=True, exist_ok=True)
        image, questions = (stage(plan, entry[key], folder / filename)
                            for key, filename in (("image", "input.jpg"), ("questions", "questions.json")))
        prompt = catalog[name]["prompt_en"]
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"The official I2W prompt for {name} is empty")
        config_path = folder / "inference.json"
        config = {"inference_type": "image2world", "name": name, "input_path": "input.jpg", "prompt": prompt}
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n")
        samples.append({"video_id": name, "content_stratum": entry["content_stratum"], "image": image,
                        "questions": questions, "cosmos_input": str(config_path.relative_to(ROOT)),
                        "cosmos_input_sha256": sha256(config_path)})
        print(f"Verified pilot inputs for {name}", flush=True)
    if len(samples) != plan["pilot_candidates"]:
        raise ValueError("The verified pilot does not match its planned sample count")
    result = {"dataset": plan["dataset"], "commit": plan["commit"], "license": plan["dataset_card_license"],
              "status": "pilot_inputs_verified_inference_and_evaluation_pending", "pilot_samples": samples}
    write = dst / "prepared_inputs.json"
    write.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
