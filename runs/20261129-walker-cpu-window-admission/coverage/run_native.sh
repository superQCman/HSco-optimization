#!/usr/bin/env bash
# Starts one bounded, offline diagnostic only. Never touches the frozen/parked rounds.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P); root=$(cd "$here/../../.." && pwd -P)
gpu=${1:?choose an idle GPU}; [[ $gpu == 0 || $gpu == 1 ]]
occupied=$(nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader); [[ -z $occupied ]]
mkdir "$here/native_output"
sha256sum "$here"/{NATIVE_DEV_LOCK.json,native_diff.py,run_native.sh,EVENTS.csv} >"$here/native_output/input_hashes.txt"
/usr/bin/time -o "$here/native_output/resource.time" -f 'client_wall_s=%e\nclient_exit=%x' docker run --rm --init --pull never --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m \
  --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges --gpus "device=$gpu" --cpuset-cpus 28 --cpus 1 --memory 8g --pids-limit 128 \
  --mount "type=bind,src=$root/wm_h100_phase0,dst=/work,readonly" \
  --mount "type=bind,src=$root/runs/20261127-wm-chiplet-p3-replay,dst=/reference,readonly" \
  --mount "type=bind,src=$root/runs/20261129-wm-chiplet-shared-path-validation,dst=/previous,readonly" \
  --mount "type=bind,src=$here,dst=/audit,readonly" --mount "type=bind,src=$here/native_output,dst=/audit/native_output" --workdir /audit \
  --env PYTHONDONTWRITEBYTECODE=1 --env MUJOCO_GL=disable --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
  --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 --env WANDB_MODE=disabled --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879 timeout 600 /work/.envs/tdmpc2/bin/python -B -u /audit/native_diff.py >"$here/native_output/console.log" 2>&1
