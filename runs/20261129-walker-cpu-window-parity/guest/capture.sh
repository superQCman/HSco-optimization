#!/usr/bin/env bash
set -euo pipefail
F=$(cd "$(dirname "$0")" && pwd -P); R=$(cd "$F/../../.." && pwd -P)
P="$R/runs/20261129-wm-chiplet-shared-path-validation"
IMAGE=sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879
GPU=1; CORE=${1:?explicitly assigned CPU 27 or 28}; [[ $CORE =~ ^(27|28)$ ]]
[[ -z $(nvidia-smi -i "$GPU" --query-compute-apps=pid --format=csv,noheader) ]]
mkdir "$F/source"; O="$F/source"
sha256sum "$F/capture.py" "$F/capture.sh" "$P/configs/TD_SCENARIO.json" "$P/configs/effective_A.json" \
    "$P/raw/P2/walker_119/trace.json" "$P/raw/P2/walker_119/aten_calls.jsonl" > "$O/PRE_CAPTURE.sha256"
printf 'seed=119\nsteps=1\nlast_fixture_event=221\nwall_cap_s=90\ncapture_bytes_cap=67108864\ngpu=%s\ncpu=%s\nimage=%s\n' "$GPU" "$CORE" "$IMAGE" > "$O/cap.txt"
/usr/bin/time -v -o "$O/capture.time" timeout --kill-after=5s 90s docker run --rm --init --pull never --network none \
  --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
  --gpus "device=$GPU" --cpuset-cpus "$CORE" --cpus 1 --memory 8g --pids-limit 128 \
  --mount "type=bind,src=$R/wm_h100_phase0,dst=/work,readonly" \
  --mount "type=bind,src=$R/runs/20261127-wm-chiplet-p3-replay,dst=/reference,readonly" \
  --mount "type=bind,src=$P,dst=/shared,readonly" \
  --mount "type=bind,src=$F/capture.py,dst=/experiment/capture.py,readonly" \
  --mount "type=bind,src=$O,dst=/out" --workdir /experiment \
  --env PYTHONDONTWRITEBYTECODE=1 --env MUJOCO_GL=disable --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
  --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 --env WANDB_MODE=disabled \
  --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  "$IMAGE" timeout --kill-after=3s 86s /work/.envs/tdmpc2/bin/python -B -u /experiment/capture.py > "$O/capture.log" 2>&1
