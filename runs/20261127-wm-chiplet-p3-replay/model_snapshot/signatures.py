"""Canonical identities for recorded logical dispatch calls and controller values."""
import hashlib
import json
import struct


VIEW_FIELDS = ("shape", "stride", "storage_offset_elements", "dtype")


def update_operator(hasher, name, inputs, outputs, scalars, index_lists):
    def views(items):
        return [[v[k] for k in VIEW_FIELDS] for v in items]

    row = [name, views(inputs), views(outputs), scalars, index_lists]
    hasher.update(json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())
    hasher.update(b"\n")


def rollout_bytes(steps):
    payload = bytearray()
    for step in steps:
        for field in ("observation", "action", "next_observation"):
            values = step[field]
            payload.extend(struct.pack("<" + "f" * len(values), *values))
        payload.extend(struct.pack("<d", step["reward"]))
    return payload


def rollout_digest(steps):
    return hashlib.sha256(rollout_bytes(steps)).hexdigest()
