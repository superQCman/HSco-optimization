#!/usr/bin/env python3
"""Select and materialize a frozen ProSim validation subset from authorized Scenario TFRecords."""

import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

import tensorflow as tf
from waymo_open_dataset.protos.scenario_pb2 import Scenario

from fetch_tdmpc2 import sha256


ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "analysis/bmk-l3-prosim/formal_design.json"
SUPPORTED_TYPES = (1, 2, 3)


def describe(scenario, horizon):
    tick = scenario.current_time_index
    if not scenario.scenario_id or tick != 10 or len(scenario.timestamps_seconds) != tick + horizon + 1:
        return None, "missing_id_or_incompatible_horizon"
    if not 0 <= scenario.sdc_track_index < len(scenario.tracks):
        return None, "missing_ego_track"
    ego = scenario.tracks[scenario.sdc_track_index]
    if tick >= len(ego.states) or not ego.states[tick].valid:
        return None, "invalid_ego_at_current_tick"
    lanes = sum(item.HasField("lane") and len(item.lane.polyline) >= 2 for item in scenario.map_features)
    if not lanes:
        return None, "no_lane_polyline"
    agents = sum(track.object_type in SUPPORTED_TYPES and len(track.states) > tick and track.states[tick].valid
                 for track in scenario.tracks)
    if agents == 0:
        return None, "no_supported_valid_agents"
    return {"scenario_id": scenario.scenario_id, "current_time_index": tick, "raw_valid_agent_count": agents,
            "raw_lane_polyline_count": lanes, "raw_map_feature_count": len(scenario.map_features)}, None


def catalog(shards, horizon):
    discovered = {}
    excluded = Counter()
    for shard in shards:
        for index, payload in enumerate(tf.compat.v1.io.tf_record_iterator(str(shard))):
            scene = Scenario()
            scene.ParseFromString(payload)
            sample, reason = describe(scene, horizon)
            if reason:
                excluded[reason] += 1
                continue
            identity = sample["scenario_id"]
            digest = hashlib.sha256(payload).hexdigest()
            if identity in discovered:
                if discovered[identity]["scenario_sha256"] != digest:
                    raise ValueError(f"Conflicting records for validation scene {identity}")
                excluded["duplicate_official_scene_id"] += 1
                continue
            sample.update(source_shard=shard.name, source_record_index=index, scenario_sha256=digest)
            discovered[identity] = sample
    return list(discovered.values()), dict(excluded)


def choose(scenes, selection):
    count = selection["per_stratum"]
    if len(scenes) < 3 * count + selection["warmup_count"]:
        raise ValueError(f"The validation pool has {len(scenes)} eligible unique scenes. At least {3 * count + selection['warmup_count']} are needed for the frozen sample and warm-up.")
    order = sorted(scenes, key=lambda row: (row["raw_valid_agent_count"], row["raw_lane_polyline_count"], row["scenario_id"]))
    positions = [len(order) // 3, 2 * len(order) // 3]
    groups = order[:positions[0]], order[positions[0]:positions[1]], order[positions[1]:]
    files, reserves = [], []
    train, val, test = selection["train_validation_test_per_stratum"]
    if train + val + test != count:
        raise ValueError("The split sizes do not match the designed stratum")
    for name, group in zip(("low", "medium", "high"), groups):
        keyed = sorted(group, key=lambda row: hashlib.sha256(f"phase0-l3-20261124\n{row['scenario_id']}".encode()).hexdigest())
        for i, row in enumerate(keyed[:count]):
            split = "train" if i < train else "validation" if i < train + val else "test"
            files.append({**row, "role": "formal", "stratum": name, "analysis_split": split})
        reserves.extend({**row, "role": "warmup", "stratum": name, "analysis_split": None} for row in keyed[count:count + 1])
    if len(reserves) < selection["warmup_count"]:
        raise ValueError("Use enough shards for two warm-up scenes from distinct strata")
    random.Random(20261124).shuffle(files)
    return files + reserves[:selection["warmup_count"]]


def stage_records(shards, samples, target):
    target.mkdir(parents=True, exist_ok=False)
    by_shard = {}
    for index, row in enumerate(samples):
        row["cache_scene_name"] = f"scene_{index}"
        by_shard.setdefault(row["source_shard"], {})[row["source_record_index"]] = index, row
    remaining = set(row["scenario_id"] for row in samples)
    for shard in shards:
        subset = by_shard.get(shard.name, {})
        if not subset:
            continue
        for index, payload in enumerate(tf.compat.v1.io.tf_record_iterator(str(shard))):
            if index not in subset:
                continue
            new_index, sample = subset[index]
            if hashlib.sha256(payload).hexdigest() != sample["scenario_sha256"]:
                raise ValueError(f"The source record changed for {sample['scenario_id']}")
            path = target / f"validation_splitted_{new_index}.tfrecords"
            with tf.io.TFRecordWriter(str(path)) as writer:
                writer.write(payload)
            sample["staged_file"] = str(path.relative_to(ROOT))
            sample["staged_sha256"] = sha256(path)
            remaining.remove(sample["scenario_id"])
    if remaining:
        raise ValueError(f"Failed to stage {len(remaining)} selected Waymo records")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shards", nargs="+", type=Path, required=True)
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--provenance", required=True, help="Authorized release location, with no credentials")
    parser.add_argument("--staged-root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    shards = sorted(path.resolve() for path in args.shards)
    if len({path.name for path in shards}) != len(shards) or any(not path.is_file() or not path.name.startswith("validation") for path in shards):
        parser.error("Use distinct official validation TFRecord shards")
    if args.manifest.exists():
        raise FileExistsError("Retain the first frozen formal scene manifest")
    target = args.staged_root.resolve()
    target.relative_to(ROOT)
    design = json.loads(DESIGN.read_text())
    files = [{"file": path.name, "bytes": path.stat().st_size, "sha256": sha256(path)} for path in shards]
    candidates, excluded = catalog(shards, design["rollout_steps"])
    samples = choose(candidates, design["sample_selection"])
    stage_records(shards, samples, target / "validation_splitted")
    manifest = {"status": "frozen_validation_samples", "dataset_version": args.dataset_version,
                "provenance": args.provenance, "source_shards": files, "design_sha256": sha256(DESIGN),
                "eligible_source_scenes": len(candidates), "excluded_source_records": excluded,
                "waymo_root": str(target.relative_to(ROOT)), "cache_root": str((target / "trajdata_cache").relative_to(ROOT)),
                "samples": samples}
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    with args.manifest.open("x") as file:
        json.dump(manifest, file, indent=2)
        file.write("\n")
    print(f"Frozen {sum(row['role'] == 'formal' for row in samples)} official validation scenarios and staged {len(samples)} records")


if __name__ == "__main__":
    main()
