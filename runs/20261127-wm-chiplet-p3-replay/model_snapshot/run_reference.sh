#!/usr/bin/env bash
set -euo pipefail
phase=${1:?phase P0, P2 or P3 required}
entry=${2:?entry filename required}
shift 2
here=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
workspace=$(cd -- "$here/../.." && pwd -P)
case "$phase" in
  P0) timeout_s=90 ;;
  P2) timeout_s=$(python3 -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["P2"]["launch_timeout_s"])' "$here/configs/BUDGET_LOCK.json") ;;
  P3) timeout_s=150 ;;
  *) exit 2 ;;
esac
case "$entry" in
  capture_common_fp32.py) ;;
  *) exit 2 ;;
esac
profile=0
for gpu in 0 1; do
  active=$(timeout 8s nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader)
  if [[ -z $active ]]; then
    profile=$gpu
    break
  fi
  if [[ $gpu == 1 ]]; then
    printf '%s\n' 'Both reference GPUs have active compute processes.'
    exit 3
  fi
done
gpu_status() {
  timeout 8s nvidia-smi -i "$profile" --query-gpu=index,name,memory.used,utilization.gpu,mig.mode.current --format=csv,noheader
}
gpu_status
container="wm-chiplet-$(basename "$here")-$phase-$$"
trap 'gpu_status || true' EXIT
container_at=$(date +%s.%N)
code=0
timeout --signal=TERM --kill-after=10s "${timeout_s}s" docker run --rm --init --pull never --network none \
  --name "$container" --label "wm-chiplet-run=$(basename "$here")" \
  --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m \
  --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
  --gpus "device=$profile" --cpus 2 --memory 8g --pids-limit 128 \
  --mount "type=bind,src=$workspace/wm_h100_phase0,dst=/work,readonly" \
  --mount "type=bind,src=$here,dst=/run-evidence" --workdir /run-evidence \
  --env HOME=/tmp --env PYTHONDONTWRITEBYTECODE=1 --env MUJOCO_GL=disable \
  --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
  --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 --env WANDB_MODE=disabled \
  --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879 \
  /work/.envs/tdmpc2/bin/python -B -u "/run-evidence/model_snapshot/$entry" "$@" || code=$?
container_done=$(date +%s.%N)
awk -v begin="$container_at" -v end="$container_done" 'BEGIN {printf "gpu_container_wall_s=%.6f\n", end-begin}'
exit "$code"
