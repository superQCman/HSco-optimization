#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
device=${1:?Specify the UUID of the idle H100}
pilot=${2:?Specify the completed H100 pilot run}
mode=${3:?Specify activity or ncu}
if [[ ! $pilot =~ ^[a-zA-Z0-9_-]+$ || ! $mode =~ ^(activity|ncu)$ ]]; then
    exit 2
fi
ncu=/usr/local/cuda-12.8/nsight-compute-2025.1.0
mounts=()
prefix=()
for position in low high; do
    if [[ -n $(nvidia-smi -i "$device" --query-compute-apps=pid --format=csv,noheader) ]]; then
        printf 'H100 busy at the start of the selected trace.\n' >&2
        exit 2
    fi
    label="motion-${mode}-${position}-v1"
    out="$phase0/runs/bmk-l3-scenestreamer/$label"
    mkdir -- "$out"
    mkdir -- "$out/tmp"
    snapshot() {
        nvidia-smi -i "$device" --query-gpu=name,uuid,clocks.sm,clocks.mem,temperature.gpu,memory.used --format=csv
        nvidia-smi -i "$device" --query-compute-apps=pid,used_gpu_memory --format=csv
    }
    snapshot > "$out/gpu_before.csv"
    if [[ $mode == ncu ]]; then
        mounts=(--mount "type=bind,src=$ncu,dst=/opt/phase0-ncu,readonly")
        prefix=(/opt/phase0-ncu/ncu --clock-control none --cache-control none --replay-mode app-range
            --metrics dram__bytes_read.sum,dram__bytes_write.sum --nvtx --nvtx-include 'phase0_scenestreamer_motion_8/'
            --export /results/motion_counters)
    fi
    trap 'snapshot > "$out/gpu_after.csv"' EXIT
    {
        printf '%s\n' "$(date --utc --iso-8601=seconds) starting SceneStreamer $mode $position"
        docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
            --security-opt no-new-privileges --gpus "device=$device" "${mounts[@]}" \
            --mount "type=bind,src=$phase0,dst=/work,readonly" --mount "type=bind,src=$out,dst=/results" --workdir /results \
            --env HOME=/tmp --env TMPDIR=/results/tmp --env PYTHONDONTWRITEBYTECODE=1 --env WANDB_MODE=disabled \
            --env OMP_NUM_THREADS=4 --env OPENBLAS_NUM_THREADS=1 \
            --env PYTHONPATH=/work/.cache/l3/scenestreamer/pydeps:/work/.cache/l3/scenestreamer/ScenarioNet:/work/sources/SceneStreamer \
            wm-phase0-prosim:cu128-20261124 "${prefix[@]}" /work/.envs/prosim-demo/bin/python -B -u \
            /work/scripts/l3_scenestreamer_motion_probe.py --case "$position" --mode "$mode" --output /results \
            --pilot "/work/runs/bmk-l3-scenestreamer/$pilot" \
            --checkpoint /work/.cache/l3/scenestreamer/weights/scenestreamer-full-large.ckpt
        if [[ $mode == ncu ]]; then
            "$ncu/ncu" --import "$out/motion_counters.ncu-rep" --page raw --csv > "$out/hbm.csv"
        fi
        printf '%s\n' "$(date --utc --iso-8601=seconds) finished SceneStreamer $mode $position"
    } 2>&1 | tee "$out/host.log"
    snapshot > "$out/gpu_after.csv"
    trap - EXIT
done
