#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
gpu=${1:?Provide the UUID of the idle complete H100}
toolkit=/usr/local/cuda-12.8
build="$phase0/.build/calibrate"
out=$(mktemp -d "$phase0/platform/calibration.XXXXXX")
printf '%s\n' "$out"
mkdir -p "$(dirname -- "$build")"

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

"$toolkit/bin/nvcc" -O3 -arch=sm_90 "$phase0/scripts/calibrate.cu" -o "$build" \
    -L"$toolkit/lib64" -lcublas -Xlinker "-rpath=$toolkit/lib64" \
    > "$out/compile.log" 2>&1
export CUDA_VISIBLE_DEVICES="$gpu"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
# nsys and ncu profile separate executions. They do not contribute to the service timings.
for mode in gemm triad; do
    for repeat in 1 2 3; do
        "$build" "$mode" 60 10 > "$out/timing-${mode}-${repeat}.json"
    done
done

nsys profile --trace=cuda,nvtx,osrt --sample=none --cpuctxsw=none \
    -o "$out/nsys-triad" "$build" triad 3 1 > "$out/nsys-triad.log" 2>&1 || true
if [[ -f $out/nsys-triad.nsys-rep ]]; then
    nsys stats --report cuda_gpu_kern_sum --format csv "$out/nsys-triad.nsys-rep" \
        > "$out/nsys-triad-kernels.csv" 2> "$out/nsys-stats.log" || true
fi

if "$toolkit/bin/ncu" --query-metrics --query-metrics-mode suffix --metrics 'dram__bytes_read,dram__bytes_write' \
    > "$out/ncu-metrics.txt" 2>&1; then
    # The existing shared file in /tmp cannot be opened by this user. Nsight's
    # documented temporary-directory override requires no concurrent Nsight Compute.
    if pgrep -x 'ncu|ncu-ui' > "$out/ncu-active-processes.txt"; then
        printf 'Counter calibration deferred because another Nsight Compute instance is active.\n' >&2
        exit 0
    fi
    mkdir -p "$out/tmp"
    for mode in triad gemm; do
        TMPDIR="$out/tmp" "$toolkit/bin/ncu" --clock-control none --cache-control none \
            --metrics dram__bytes_read.sum,dram__bytes_write.sum \
            --launch-skip 1 --launch-count 1 --export "$out/ncu-$mode" \
            "$build" "$mode" 1 0 > "$out/ncu-$mode.log" 2>&1 || continue
        if [[ -f $out/ncu-$mode.ncu-rep ]]; then
            "$toolkit/bin/ncu" --import "$out/ncu-$mode.ncu-rep" --page raw --csv \
                > "$out/ncu-$mode.csv" 2>> "$out/ncu-$mode.log"
        fi
    done
fi
