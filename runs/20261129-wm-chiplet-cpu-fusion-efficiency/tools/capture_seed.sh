#!/usr/bin/env bash
set -euo pipefail
seed=$1
case $seed in 106|137) ;; *) exit 2 ;; esac
here=$(pwd -P)
repo=$(cd ../.. && pwd -P)
gpu=
for idx in 0 1; do
  used=$(nvidia-smi -i "$idx" --query-compute-apps=pid --format=csv,noheader)
  if [[ -z "$used" ]]; then gpu=$idx; break; fi
done
[[ -n "$gpu" ]] || exit 3
nvidia-smi -i "$gpu" --query-gpu=index,name,memory.used,utilization.gpu --format=csv,noheader
docker run --rm --init --pull never --network none \
  --name "wm-cpu-speed-$seed-$$" --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m \
  --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
  --gpus "device=$gpu" --cpuset-cpus 27,28 --cpus 2 --memory 8g --pids-limit 128 \
  --mount "type=bind,src=$repo/wm_h100_phase0,dst=/work,readonly" \
  --mount "type=bind,src=$repo/runs/20261127-wm-chiplet-p3-replay/model_snapshot,dst=/reference/model_snapshot,readonly" \
  --mount "type=bind,src=$repo/runs/20261127-wm-chiplet-p3-replay/raw/P2/td_capture,dst=/prior,readonly" \
  --mount "type=bind,src=$here/configs,dst=/run-evidence/configs,readonly" \
  --mount "type=bind,src=$here/tools,dst=/run-evidence/tools,readonly" \
  --mount "type=bind,src=$here/raw/P2,dst=/run-evidence/raw/P2" --workdir /run-evidence \
  --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 --env PYTHONDONTWRITEBYTECODE=1 \
  --env MUJOCO_GL=disable --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 \
  --env WANDB_MODE=disabled --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879 \
  /work/.envs/tdmpc2/bin/python -B -u /run-evidence/tools/capture.py "$seed"
