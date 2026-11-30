#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
device=${1:?Specify cpu or the UUID of an idle H100}
stage=${2:?Specify smoke, pilot, replay-smoke, replay-pilot or replay-activity}
label=${3:?Specify a new run label}
sharing=${4:-}
if [[ ! $label =~ ^[a-zA-Z0-9_-]+$ || ! $stage =~ ^(smoke|pilot|replay-smoke|replay-pilot|replay-activity)$ ]]; then
    exit 2
fi
runner=l3_scenestreamer_screen.py
if [[ $stage == replay-* ]]; then
    runner=l3_scenestreamer_replay.py
fi

out="$phase0/runs/bmk-l3-scenestreamer/$label"
gpu_args=()
screen_args=()
runtime_device=cpu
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
        if (( free_mb < 12288 )); then
            printf 'Shared GPU has %s MiB free at launch.\n' "$free_mb" >&2
            exit 2
        fi
        screen_args=(--shared-gpu)
    fi
    gpu_args=(--gpus "device=$device")
    runtime_device=cuda
fi
if [[ $stage == replay-activity ]]; then
    screen_args+=(--targets /work/analysis/bmk-l3-scenestreamer/recorded-replay/activity_targets.json)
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
printf '%s\n' "$(date --utc --iso-8601=seconds) starting SceneStreamer $stage on $device"
docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges "${gpu_args[@]}" \
    --mount "type=bind,src=$phase0,dst=/work,readonly" \
    --mount "type=bind,src=$out,dst=/results" --workdir /results \
    --env HOME=/tmp --env PYTHONDONTWRITEBYTECODE=1 --env WANDB_MODE=disabled --env HF_HUB_OFFLINE=1 \
    --env OMP_NUM_THREADS=4 --env OPENBLAS_NUM_THREADS=1 \
    --env PYTHONPATH=/work/.cache/l3/scenestreamer/pydeps:/work/.cache/l3/scenestreamer/ScenarioNet:/work/sources/SceneStreamer \
    wm-phase0-prosim:cu128-20261124 /work/.envs/prosim-demo/bin/python -B -u "/work/scripts/$runner" \
    --device "$runtime_device" --stage "${stage#replay-}" --output /results "${screen_args[@]}" \
    --checkpoint /work/.cache/l3/scenestreamer/weights/scenestreamer-full-large.ckpt
printf '%s\n' "$(date --utc --iso-8601=seconds) finished SceneStreamer $stage on $device"
