#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
device=${1:?Specify cpu or the UUID of an idle H100}
stage=${2:?Specify smoke, pilot, repeatability or activity}
label=${3:?Specify a new run label}
sharing=${4:-}
diagnostic=${5:-}
canonical=${6:-}
deterministic=${7:-}
if [[ ! $label =~ ^[a-zA-Z0-9_-]+$ || ! $stage =~ ^(smoke|pilot|repeatability|activity)$ ]]; then
    exit 2
fi

out="$phase0/runs/bmk-l3-worldparticle/$label"
gpu_args=()
screen_args=()
runtime_args=()
runtime_device=cpu
attention=sdpa
if [[ $device != cpu ]]; then
    if [[ $device != GPU-* || $(nvidia-smi -i "$device" --query-gpu=name --format=csv,noheader) != *H100* ]]; then
        printf 'Specify a full H100 GPU UUID.\n' >&2
        exit 2
    fi
    active=$(nvidia-smi -i "$device" --query-compute-apps=pid --format=csv,noheader)
    if [[ -n $active && $sharing != --allow-shared ]]; then
        printf 'GPU %s is in use.\n' "$device" >&2
        exit 2
    fi
    if [[ -n $active && $sharing == --allow-shared ]]; then
        free_mb=$(nvidia-smi -i "$device" --query-gpu=memory.free --format=csv,noheader,nounits)
        if (( free_mb < 20480 )); then
            printf 'Shared GPU has %s MiB free at launch.\n' "$free_mb" >&2
            exit 2
        fi
        screen_args=(--shared-gpu)
    fi
    gpu_args=(--gpus "device=$device")
    runtime_device=cuda
    attention=flash_attn
    if [[ $diagnostic == --sdpa-diagnostic ]]; then
        attention=sdpa
        screen_args+=(--sdpa-diagnostic)
    fi
fi
if [[ $canonical == --canonical-neighbors && $stage == repeatability ]]; then
    screen_args+=(--canonical-neighbors)
fi
if [[ $deterministic == --deterministic-ops && $stage == repeatability ]]; then
    runtime_args+=(--env CUBLAS_WORKSPACE_CONFIG=:4096:8)
    screen_args+=(--deterministic-ops)
fi
if [[ $stage == activity ]]; then
    pilot=${PHASE0_WORLD_PARTICLE_REFERENCE_PILOT:?Specify the completed pilot label for GPU activity}
    if [[ ! $pilot =~ ^[a-zA-Z0-9_-]+$ ]]; then
        exit 2
    fi
    screen_args+=(--reference-pilot "/work/runs/bmk-l3-worldparticle/$pilot")
fi

mkdir -p -- "$(dirname -- "$out")"
mkdir -- "$out"
exec > >(tee "$out/host.log") 2>&1
snapshot() {
    nvidia-smi -i "$device" --query-gpu=name,uuid,clocks.sm,clocks.mem,temperature.gpu,memory.used --format=csv
    nvidia-smi -i "$device" --query-compute-apps=pid,used_gpu_memory --format=csv
}
if [[ $runtime_device == cuda ]]; then
    snapshot > "$out/gpu_before.csv"
    nvidia-smi -i "$device" --query-gpu=timestamp,utilization.gpu,memory.used,clocks.sm,temperature.gpu \
        --format=csv --loop-ms=500 > "$out/gpu_utilization.csv" &
    monitor=$!
    trap 'kill "$monitor" 2>/dev/null || true; snapshot > "$out/gpu_after.csv"' EXIT
fi
runtime=/work/.cache/l3/worldparticle
paths="$runtime/runtime-ops/site:$runtime/runtime-torch-pypi/site:$runtime/runtime-flash/site:/work/sources/WorldParticle:/work/.cache/l3/scenestreamer/pydeps"
printf '%s\n' "$(date --utc --iso-8601=seconds) starting WorldParticle $stage on $device"
docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges "${gpu_args[@]}" "${runtime_args[@]}" \
    --mount "type=bind,src=$phase0,dst=/work,readonly" \
    --mount "type=bind,src=$out,dst=/results" --workdir /results \
    --env HOME=/tmp --env PYTHONDONTWRITEBYTECODE=1 --env ATTN_IMPL="$attention" \
    --env OMP_NUM_THREADS=4 --env OPENBLAS_NUM_THREADS=1 --env PYTHONPATH="$paths" \
    wm-phase0-prosim:cu128-20261124 /work/.envs/prosim-demo/bin/python -B -u /work/scripts/l3_worldparticle_screen.py \
    --device "$runtime_device" --stage "$stage" --output /results --assets "$runtime/assets" "${screen_args[@]}" \
    --asset-plan /work/deployment/bmk-l3-worldparticle/asset_plan.json
printf '%s\n' "$(date --utc --iso-8601=seconds) finished WorldParticle $stage on $device"
