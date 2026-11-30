#!/usr/bin/env bash
set -euo pipefail
run=$(pwd -P)
world=$(realpath ../../wm_h100_phase0)
parent=$(realpath ../20261127-wm-chiplet-p3-replay)
base=$(realpath ../20261127-wm-chiplet-p4-baselines)
test -s derived/paper_core/PAPER_SCORES.json
test -s configs/FRAGMENT_BUDGET_LOCK.json
test ! -e runtime/work/tail_values
device=""
for candidate in 0 1; do
    active=$(nvidia-smi -i "$candidate" --query-compute-apps=pid --format=csv,noheader)
    if [[ -z "$active" ]]; then
        device="$candidate"
        break
    fi
done
test -n "$device"
docker run --rm --init --pull never --network none \
    --name "wm-npu-tail-$USER-$$" --label "wm-chiplet-run=$(basename "$run")" \
    --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m \
    --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
    --gpus "device=$device" --cpus 2 --memory 8g --pids-limit 128 \
    --mount "type=bind,src=$world,dst=/work,readonly" \
    --mount "type=bind,src=$parent,dst=/old,readonly" \
    --mount "type=bind,src=$base,dst=/base,readonly" \
    --mount "type=bind,src=$run,dst=/probe" --workdir /probe \
    --env PYTHONDONTWRITEBYTECODE=1 --env MUJOCO_GL=disable --env XDG_CACHE_HOME=/tmp/wm-tail-cache \
    --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
    --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 \
    --env WANDB_MODE=disabled --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
    sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879 \
    /work/.envs/tdmpc2/bin/python -B -u /probe/tools/capture_real_tail.py

