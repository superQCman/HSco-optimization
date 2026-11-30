#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
gpu=${1:?Provide the UUID of the idle complete H100}
shift
label=${1:?Provide a new run label}
shift
if [[ ! $label =~ ^[a-zA-Z0-9_-]+$ ]]; then
    printf 'Invalid run label.\n' >&2
    exit 2
fi

out="$phase0/runs/bmk-l1-tdmpc2-adarep/$label"
mkdir -p -- "$(dirname -- "$out")"
mkdir -- "$out"
exec > >(tee "$out/host.log") 2>&1
gpu_snapshot() {
    nvidia-smi -i "$gpu" --query-gpu=index,name,uuid,memory.used,utilization.gpu,temperature.gpu,clocks.sm,clocks.mem,mig.mode.current --format=csv
    nvidia-smi -i "$gpu" --query-compute-apps=pid,used_gpu_memory --format=csv
}

gpu_snapshot > "$out/gpu_before.csv"
active=$(nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader)
profile=${PHASE0_L1_PROFILER:-none}
if [[ -n $active ]]; then
    if [[ $profile != nsys || ${PHASE0_L1_ALLOW_SHARED_NSYS:-0} != 1 ]]; then
        printf 'GPU %s is in use.\n' "$gpu" >&2
        exit 2
    fi
    free_mb=$(nvidia-smi -i "$gpu" --query-gpu=memory.free --format=csv,noheader,nounits)
    if (( free_mb < 12288 )); then
        printf 'Shared GPU has %s MiB free at launch.\n' "$free_mb" >&2
        exit 2
    fi
    printf 'Shared GPU. Exploratory Nsight Systems trace.\n'
fi
nvidia-smi -i "$gpu" --query-gpu=timestamp,memory.used,utilization.gpu,temperature.gpu,clocks.sm,clocks.mem,power.draw \
    --format=csv --loop=1 > "$out/gpu_telemetry.csv" &
telemetry_pid=$!
trap 'kill "$telemetry_pid" 2>/dev/null || true; wait "$telemetry_pid" 2>/dev/null || true; gpu_snapshot > "$out/gpu_after.csv"' EXIT
image='pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime'
for argument in "$@"; do
    if [[ $argument == --compile ]]; then
        image='wm-phase0-tdmpc2:cu128-20261124'
    fi
done
mounts=()
prefix=()
profiler_env=()
entry=/work/scripts/l1_episode.py
cpu_args=()
if [[ -n ${PHASE0_L1_CPUSET:-} ]]; then
    [[ ( $profile == none || $profile == nsys ) && $PHASE0_L1_CPUSET =~ ^[0-9]+(,[0-9]+)*$ ]]
    cpu_args+=(--cpuset-cpus "$PHASE0_L1_CPUSET")
    if [[ -n ${PHASE0_L1_CPU_QUOTA_US:-} ]]; then
        [[ $PHASE0_L1_CPU_QUOTA_US =~ ^[0-9]+$ ]]
        cpu_args+=(--cpu-period 10000 --cpu-quota "$PHASE0_L1_CPU_QUOTA_US")
    fi
    entry=/work/scripts/l1_intervention_entry.py
fi
case "$profile" in
    none) ;;
    nsys)
        mounts+=(--mount 'type=bind,src=/opt/nvidia/nsight-systems/2025.3.1,dst=/opt/phase0-nsys,ro')
        prefix+=(/opt/phase0-nsys/target-linux-x64/nsys profile --trace=cuda,nvtx,osrt
            --sample=none --cpuctxsw=none --cuda-graph-trace=node --capture-range=cudaProfilerApi
            --capture-range-end=stop
            -o "/work/runs/bmk-l1-tdmpc2-adarep/$label/trace")
        set -- "$@" --nsys-capture-api
        ;;
    ncu)
        if pgrep -x 'ncu|ncu-ui' > "$out/ncu-active-processes.txt"; then
            printf 'Another Nsight Compute instance is active.\n' >&2
            exit 2
        fi
        nvtx=${PHASE0_L1_NVTX:?Provide the selected natural step NVTX range}
        read -r -a nvtx_ranges <<< "$nvtx"
        mkdir -p "$out/tmp"
        profiler_env+=(--env "TMPDIR=/work/runs/bmk-l1-tdmpc2-adarep/$label/tmp")
        entry=/work/scripts/l1_replay_entry.py
        mounts+=(--mount 'type=bind,src=/usr/local/cuda-12.8/nsight-compute-2025.1.0,dst=/opt/phase0-ncu,ro')
        prefix+=(/opt/phase0-ncu/ncu --clock-control none --cache-control none
            --replay-mode app-range
            --metrics dram__bytes_read.sum,dram__bytes_write.sum --nvtx)
        for range in "${nvtx_ranges[@]}"; do
            prefix+=(--nvtx-include "$range")
        done
        prefix+=(--export "/work/runs/bmk-l1-tdmpc2-adarep/$label/counters")
        ;;
    *) printf 'Unsupported profiler %s\n' "$profile" >&2; exit 2 ;;
esac
printf '%s\n' "$(date --utc --iso-8601=seconds) starting $label on $gpu"
printf 'Profiler: %s\n' "$profile"
printf 'Arguments:'
printf ' %q' "${prefix[@]}" "$@"
printf '\n'
if ((${#cpu_args[@]})); then
    printf 'CPU container configuration:'
    printf ' %q' "${cpu_args[@]}"
    printf '\n'
fi

docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges --gpus "device=$gpu" \
    --mount "type=bind,src=$phase0,dst=/work" --workdir /work "${mounts[@]}" "${cpu_args[@]}" \
    --env HOME=/tmp --env PYTHONDONTWRITEBYTECODE=1 --env MUJOCO_GL=disable \
    --env MKL_NUM_THREADS=1 --env OMP_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
    --env TORCHINDUCTOR_CACHE_DIR=/work/.cache/tdmpc2/inductor --env TORCHINDUCTOR_COMPILE_THREADS=2 \
    --env TRITON_CACHE_DIR=/work/.cache/tdmpc2/triton \
    --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env WANDB_MODE=disabled \
    "${profiler_env[@]}" "$image" "${prefix[@]}" /work/.envs/tdmpc2/bin/python -B -u "$entry" \
    --output "/work/runs/bmk-l1-tdmpc2-adarep/$label/episodes" "$@"

if [[ $profile == nsys && -f $out/trace.nsys-rep ]]; then
    nsys export --type sqlite --output "$out/trace.sqlite" "$out/trace.nsys-rep" > "$out/nsys_export.log" 2>&1 || true
    nsys stats --report cuda_gpu_kern_sum,nvtx_gpu_proj_sum --format csv --output "$out/stats" \
        "$out/trace.nsys-rep" > "$out/nsys_stats.log" 2>&1 || true
fi
if [[ $profile == ncu && -f $out/counters.ncu-rep ]]; then
    /usr/local/cuda-12.8/bin/ncu --import "$out/counters.ncu-rep" --page raw --csv > "$out/counters.csv"
    /usr/local/cuda-12.8/bin/ncu --import "$out/counters.ncu-rep" --page details --csv --print-nvtx-rename kernel > "$out/counters_by_range.csv"
fi

printf '%s\n' "$(date --utc --iso-8601=seconds) finished $label"
