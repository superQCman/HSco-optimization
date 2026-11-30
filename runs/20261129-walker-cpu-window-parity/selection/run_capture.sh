#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P); root=$(cd "$here/../../.." && pwd -P)
cpu=${1:?choose a coordinated idle CPU}; [[ $cpu == 27 || $cpu == 28 ]]
gpu=1
old="$root/runs/20261129-walker-cpu-window-admission/coverage"
previous="$root/runs/20261129-wm-chiplet-shared-path-validation"
reference="$root/runs/20261127-wm-chiplet-p3-replay"
[[ -z $(nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader) ]]
mkdir "$here/raw"
sha256sum "$here"/{capture_topk.py,run_capture.sh} "$old"/{NATIVE_DEV_LOCK.json,native_diff.py,EVENTS.csv,native_output/events.jsonl} "$previous"/{configs/TD_SCENARIO.json,configs/effective_A.json,raw/P2/walker_119/trace.json} "$reference"/model_snapshot/{capture_td.py,capture_common_fp32.py,mapping.py} > "$here/raw/input_hashes.txt"
/usr/bin/time -o "$here/raw/resource.time" -f 'client_wall_s=%e\nclient_exit=%x' docker run --rm --init --pull never --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m \
  --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges --gpus "device=$gpu" --cpuset-cpus "$cpu" --cpus 1 --memory 8g --pids-limit 128 \
  --mount "type=bind,src=$root/wm_h100_phase0,dst=/work,readonly" \
  --mount "type=bind,src=$reference,dst=/reference,readonly" \
  --mount "type=bind,src=$previous,dst=/previous,readonly" \
  --mount "type=bind,src=$old,dst=/admission,readonly" \
  --mount "type=bind,src=$here,dst=/selection,readonly" --mount "type=bind,src=$here/raw,dst=/selection/raw" --workdir /selection \
  --env "WALKER_CPU=$cpu" --env PYTHONDONTWRITEBYTECODE=1 --env MUJOCO_GL=disable --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
  --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 --env WANDB_MODE=disabled --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879 timeout 600 /work/.envs/tdmpc2/bin/python -B -u /selection/capture_topk.py >"$here/raw/console.log" 2>&1
