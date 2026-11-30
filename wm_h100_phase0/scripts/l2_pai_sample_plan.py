#!/usr/bin/env python3
"""Select disjoint PAI-Bench-G input candidates from its official content categories."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from fetch_tdmpc2 import sha256


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "deployment/bmk-l2-cosmos-worldcache/pai_bench"
STRATA = {
    "vehicles_robots_industry": {"av", "robot", "industry"},
    "human": {"human"},
    "common_physics_misc": {"common", "physics", "misc"},
}
COUNTS = {"vehicles_robots_industry": (5, 1), "human": (4, 2), "common_physics_misc": (5, 2)}


def main():
    source = json.loads((DATA / "source_snapshot.json").read_text())
    metadata_path = DATA / "cosmos_predict2_bench_full_info.json"
    catalog = json.loads(metadata_path.read_text())
    listed = {row["name"]: row for row in source["files"]}
    known_prefix = {prefix: group for group, prefixes in STRATA.items() for prefix in prefixes}
    by_group = defaultdict(list)
    seen = set()
    excluded = []
    for row in catalog:
        video_id = row["video_id"]
        if video_id in seen:
            raise ValueError(f"PAI-Bench-G contains more than one row for {video_id}")
        seen.add(video_id)
        category = video_id.split("_", 1)[0]
        group = known_prefix[category]
        image = f"condition_image/{row['image_name']}"
        questions = f"vqa/{video_id}.json"
        if image not in listed or questions not in listed:
            excluded.append({"video_id": video_id, "missing": [key for key in (image, questions) if key not in listed]})
            continue
        score = hashlib.sha256(f"{source['revision']}\n{group}\n{video_id}".encode()).hexdigest()
        by_group[group].append((score, {
            "video_id": video_id, "source_category": category, "content_stratum": group,
            "image": listed[image], "questions": listed[questions],
        }))
    selected = []
    for group, items in by_group.items():
        training, validation = COUNTS[group]
        if len(items) < 10:
            raise ValueError(f"Insufficient legal candidates in {group}")
        for index, (_, item) in enumerate(sorted(items, key=lambda pair: pair[0])[:10]):
            if index < 2:
                item.update(phase="pilot", split=None)
            else:
                ordinal = index - 2
                split = "train" if ordinal < training else "validation" if ordinal < training + validation else "test"
                item.update(phase="formal_candidate", split=split)
            selected.append(item)
    output = {
        "dataset": source["repo"], "commit": source["revision"], "metadata_sha256": sha256(metadata_path),
        "dataset_card_license": "CC-BY-NC-4.0",
        "status": "metadata_candidates_only_no_generation_or_evaluation",
        "stratification": "Source content prefixes grouped before any model output. Corpus has no observed motion intensity labels.",
        "eligible_corpus_by_stratum": {group: len(items) for group, items in by_group.items()},
        "excluded_incomplete_inputs": excluded, "pilot_candidates": 6, "formal_candidates": 24,
        "formal_sample_is_unseen": True, "formal_run_parameters_frozen": False,
        "quality_evaluator_ready": False, "selected": selected,
    }
    (DATA / "input_candidate_manifest.json").write_text(json.dumps(output, indent=2) + "\n")
    print(f"Planned {len(selected)} independent input IDs across {len(STRATA)} content strata")


if __name__ == "__main__":
    main()
