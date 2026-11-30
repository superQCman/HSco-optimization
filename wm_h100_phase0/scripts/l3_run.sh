#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
device=${1:?Use cpu to validate inputs or the UUID of the idle complete H100}
shift
label=${1:?Provide a new run label}
shift
if [[ ! $label =~ ^[a-zA-Z0-9_-]+$ ]]; then
    printf 'Invalid run label.\n' >&2
    exit 2
fi
out="$phase0/runs/bmk-l3-prosim/$label"
mkdir -p -- "$(dirname -- "$out")"
mkdir -- "$out"
exec > >(tee "$out/host.log") 2>&1
gpu_args=()
runner_args=()
runtime_env=()
if [[ -n ${PHASE0_L3_CUBLAS_WORKSPACE_CONFIG:-} ]]; then
    runtime_env+=(--env "CUBLAS_WORKSPACE_CONFIG=$PHASE0_L3_CUBLAS_WORKSPACE_CONFIG")
fi

if [[ $device == cpu ]]; then
    runner_args+=(--check-data)
else
    gpu_args+=(--gpus "device=$device")
    snapshot() {
        nvidia-smi -i "$device" --query-gpu=index,name,uuid,memory.used,temperature.gpu,clocks.sm,clocks.mem,mig.mode.current --format=csv
        nvidia-smi -i "$device" --query-compute-apps=pid,used_gpu_memory --format=csv
    }
    snapshot > "$out/gpu_before.csv"
    active=$(nvidia-smi -i "$device" --query-compute-apps=pid --format=csv,noheader)
    if [[ -n $active ]]; then
        printf 'GPU %s is in use.\n' "$device" >&2
        exit 2
    fi
    trap 'snapshot > "$out/gpu_after.csv"' EXIT
fi
printf '%s\n' "$(date --utc --iso-8601=seconds) starting ProSim $label on $device"

docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges "${gpu_args[@]}" \
    --mount "type=bind,src=$phase0,dst=/work" --workdir /work \
    --env HOME=/tmp --env PYTHONDONTWRITEBYTECODE=1 --env WANDB_MODE=disabled \
    --env OPENBLAS_NUM_THREADS=1 --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 \
    --env TF_FORCE_GPU_ALLOW_GROWTH=true "${runtime_env[@]}" \
    wm-phase0-prosim:cu128-20261124 /work/.envs/prosim-demo/bin/python -B -u \
    /work/scripts/l3_prosim.py --output "/work/runs/bmk-l3-prosim/$label/episodes" "${runner_args[@]}" "$@"

printf '%s\n' "$(date --utc --iso-8601=seconds) finished ProSim $label"
