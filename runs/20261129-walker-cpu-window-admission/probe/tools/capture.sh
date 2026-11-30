#!/usr/bin/env bash
set -euo pipefail
p=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
repo=$(cd -- "$p/../../.." && pwd -P)
image=sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879
gpu=
for idx in 0 1; do
  used=$(nvidia-smi -i "$idx" --query-compute-apps=pid --format=csv,noheader)
  if [[ -z "$used" ]]; then gpu=$idx; break; fi
done
[[ -n "$gpu" ]]
[[ ! -e "$p/raw/capture/149" ]]
nvidia-smi -i "$gpu" --query-gpu=index,name,memory.used,utilization.gpu --format=csv,noheader
set -x
timeout --signal=TERM --kill-after=20s 180s docker run --rm --init --pull never --network none \
  --name "wm-window-probe-149-$$" --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m \
  --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
  --gpus "device=$gpu" --cpuset-cpus 27,28 --cpus 2 --memory 8g --pids-limit 128 \
  --mount "type=bind,src=$repo/wm_h100_phase0,dst=/work,readonly" \
  --mount "type=bind,src=$repo/runs/20261127-wm-chiplet-p3-replay/model_snapshot,dst=/reference/model_snapshot,readonly" \
  --mount "type=bind,src=$p/configs,dst=/run-evidence/configs,readonly" \
  --mount "type=bind,src=$p/tools,dst=/run-evidence/tools,readonly" \
  --mount "type=bind,src=$p/raw/capture,dst=/run-evidence/raw/capture" --workdir /run-evidence \
  --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 --env PYTHONDONTWRITEBYTECODE=1 \
  --env MUJOCO_GL=disable --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 \
  --env WANDB_MODE=disabled --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  "$image" /work/.envs/tdmpc2/bin/python -B -u /run-evidence/tools/capture.py 149
