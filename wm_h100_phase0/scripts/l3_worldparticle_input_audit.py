#!/usr/bin/env python3
"""Check real fancy_fluid validation snapshots and their geometric edge potential."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
import yaml


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checkpoint-geometry", type=Path)
    args = parser.parse_args()
    config = yaml.safe_load((args.assets / "fancy_fluid/checkpoint/config.yaml").read_text())
    data = json.loads(args.manifest.read_text())
    assert data["overlap_count"] == 0 and config["data"] == "fancy_fluid"
    yaml_radius = 3 * config["radius_scale"] * config["particle_radius"]
    radius = float(np.float32(yaml_radius))
    radius_source = "published YAML before checkpoint restore"
    if args.checkpoint_geometry:
        geometry = json.loads(args.checkpoint_geometry.read_text())["checkpoint_buffers"]
        radius = geometry["model.local_feature_extractor.filter_extent_tensor"] / 2
        radius_source = "effective search radius after strict checkpoint restore"
    dt = np.float32(config["timestep"])
    gravity = np.asarray(config["gravity"], dtype=np.float32)
    rows = []
    for scene in data["selected"]:
        with np.load(args.assets / f"fancy_fluid/dataset/{scene}/{scene}.npz", allow_pickle=False) as data_file:
            position = data_file["position"].astype(np.float32, copy=False)
            velocity = data_file["velocity"].astype(np.float32, copy=False)
            box = data_file["box"].astype(np.float32, copy=False)
            assert position.ndim == box.ndim + 1 and position.shape == velocity.shape
            if not all(np.isfinite(array).all() for array in (position, velocity, box)):
                raise ValueError(f"Nonfinite validation data: {scene}")
            boxes = cKDTree(box)
            for frame in (0, 120, 300):
                vel2 = velocity[frame] + dt * gravity
                predicted = position[frame] + dt * (vel2 + velocity[frame]) / 2
                particles = cKDTree(predicted)
                fluid_edges = particles.count_neighbors(particles, radius) - particles.count_neighbors(particles, 0)
                obstacle_edges = particles.count_neighbors(boxes, radius) - particles.count_neighbors(boxes, 0)
                rows.append({"scene": scene, "frame": frame, "source_frames": position.shape[0],
                             "particles": position.shape[1], "boundary_points": box.shape[0],
                             "fluid_fluid_geometric_pairs": int(fluid_edges),
                             "fluid_boundary_geometric_pairs": int(obstacle_edges)})
    result = {"source_kind": "CPU geometry of author validation inputs after the explicit predictor only",
              "scope": "SciPy radius counts on reference frames; separate from executed Open3D convolution and model rollout",
              "radius": radius, "radius_source": radius_source, "yaml_radius": yaml_radius,
              "independent_scenes": len(data["selected"]), "observations": rows}
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    for row in rows:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
