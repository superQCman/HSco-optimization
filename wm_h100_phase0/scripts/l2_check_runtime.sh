#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
gpu=${1:?Provide the idle H100 UUID}
label=${2:?Provide a new runtime validation label}
[[ $label =~ ^runtime-[a-z0-9-]+$ ]]
image=wm-phase0-worldcache:cu128-20261124-headers
relative="runs/bmk-l2-cosmos-worldcache/$label"
out="$phase0/$relative"
deploy="$phase0/deployment/bmk-l2-cosmos-worldcache"
mkdir -p -- "$(dirname -- "$out")"
mkdir -- "$out"
exec > >(tee "$out/host.log") 2>&1
gpu_snapshot() {
    nvidia-smi -i "$gpu" --query-gpu=index,name,uuid,memory.used,utilization.gpu,temperature.gpu,clocks.sm,clocks.mem,mig.mode.current --format=csv
    nvidia-smi -i "$gpu" --query-compute-apps=pid,used_gpu_memory --format=csv
}
gpu_snapshot > "$out/gpu_before.csv"
active=$(nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader)
if [[ -n $active ]]; then
    printf 'GPU %s is in use.\n' "$gpu" >&2
    exit 2
fi
trap 'gpu_snapshot > "$out/gpu_after.csv"' EXIT
printf '%s\n' "$(date --utc --iso-8601=seconds) starting $label on $gpu"
docker image inspect "$image" --format 'image_id={{.Id}} repo_digests={{json .RepoDigests}}' > "$out/image.txt"
docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges --gpus "device=$gpu" --shm-size 2g \
    --mount "type=bind,src=$phase0,dst=/work" --workdir /work/sources/WorldCache/Models/Cosmos-Predict2.5 \
    --env HOME=/tmp --env HF_HUB_CACHE=/work/checkpoints/hub --env HF_HUB_OFFLINE=1 --env COSMOS_SMOKE=0 \
    --env COSMOS_INTERNAL=0 --env PYTHONDONTWRITEBYTECODE=1 --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 \
    --env CUDA_HOME=/work/.envs/worldcache/lib/python3.10/site-packages/nvidia/cuda_nvrtc \
    --env TORCHINDUCTOR_CACHE_DIR=/work/.cache/worldcache/inductor --env TRITON_CACHE_DIR=/work/.cache/worldcache/triton \
    "$image" bash -euc '
    python=/work/.envs/worldcache/bin/python
    "$python" -B examples/inference.py --help > "/work/$1/inference_help.txt"
    "$python" -B /work/scripts/l2_validate_runtime.py "/work/$1/runtime_validation.json"
    if ! "$python" -B -m torch.utils.collect_env > "/work/$1/runtime.txt" 2> "/work/$1/runtime_collect_env.log"; then
        "$python" -B - > "/work/$1/runtime.txt" <<PY
from importlib.metadata import distributions
import sys

import torch

print("Python", sys.version)
print("PyTorch", torch.__version__, "CUDA", torch.version.cuda)
print("GPU", torch.cuda.get_device_name())
packages = sorted((dist.metadata["Name"], dist.version) for dist in distributions())
for name, version in packages:
    print(f"{name}=={version}")
PY
    fi
    ' l2-runtime "$relative"
for evidence in inference_help.txt runtime.txt runtime_validation.json; do
    cp -- "$out/$evidence" "$deploy/$evidence.phase0-tmp"
    mv -- "$deploy/$evidence.phase0-tmp" "$deploy/$evidence"
done
cp -- "$out/image.txt" "$deploy/runtime_image.txt"
printf '%s\n' "$(date --utc --iso-8601=seconds) finished $label"
