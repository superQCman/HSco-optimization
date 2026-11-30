#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
gpu=${1:?Provide the idle H100 UUID}
label=${2:?Provide the calibration label}
cpus=${3:?Provide the task CPU affinity set}
quota=${4:-}
[[ $label =~ ^g3-calibration-[a-z0-9-]+$ && $cpus =~ ^[0-9]+(,[0-9]+)*$ ]]
cpu_args=(--cpuset-cpus "$cpus")
if [[ -n $quota ]]; then
    [[ $quota =~ ^[0-9]+$ ]]
    cpu_args+=(--cpu-period 10000 --cpu-quota "$quota")
fi
out="$phase0/runs/bmk-l1-tdmpc2-adarep/$label"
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
docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges --gpus "device=$gpu" "${cpu_args[@]}" \
    --mount "type=bind,src=$phase0,dst=/work" --workdir /work --env HOME=/tmp \
    --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
    wm-phase0-tdmpc2:cu128-20261124 /work/.envs/tdmpc2/bin/python -B scripts/l1_g3_calibrate.py \
    > "$out/calibration.json"
printf '%s\n' "$(date --utc --iso-8601=seconds) finished $label"
