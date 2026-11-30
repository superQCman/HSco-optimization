#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")/.." && pwd -P)
repo=$(cd "$here/../.." && pwd -P)
which_run=$1
case "$which_run" in
  old_operands|heldout) ;;
  *) exit 2 ;;
esac
candidate=
for gpu in 0 1; do
  compute=$(nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader)
  if [[ -z $compute ]]; then
    candidate=$gpu
    break
  fi
done
if [[ -z $candidate ]]; then
  printf '%s\n' 'Both authorized GPUs are occupied.'
  exit 3
fi
nvidia-smi -i "$candidate" --query-gpu=index,name,memory.used,utilization.gpu --format=csv,noheader
exp_begin=$(date +%s.%N)
result=0
docker run --rm --init --pull never --network none \
  --name "wm-shared-path-$which_run-$$" --label "wm-chiplet-run=$(basename "$here")" \
  --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m \
  --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
  --gpus "device=$candidate" --cpus 2 --memory 8g --pids-limit 128 \
  --mount "type=bind,src=$repo/wm_h100_phase0,dst=/work,readonly" \
  --mount "type=bind,src=$repo/runs/20261127-wm-chiplet-p3-replay,dst=/reference,readonly" \
  --mount "type=bind,src=$here,dst=/run-evidence" --workdir /run-evidence \
  --env PYTHONDONTWRITEBYTECODE=1 --env MUJOCO_GL=disable \
  --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
  --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 --env WANDB_MODE=disabled \
  --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879 \
  /work/.envs/tdmpc2/bin/python -B -u /run-evidence/tools/capture_reference.py "$which_run" || result=$?
exp_end=$(date +%s.%N)
awk -v begin="$exp_begin" -v end="$exp_end" 'BEGIN {printf "gpu_container_wall_s=%.6f\n", end-begin}'
exit "$result"
