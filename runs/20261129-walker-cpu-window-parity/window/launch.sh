#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P); root=$(cd "$here/../../.." && pwd -P)
which=${1:?source or target}; label=${2:?attempt name}; core=${3:?27 or 28}; gpu=${4:?0 or 1}
[[ $label =~ ^[a-z0-9_-]+$ && $core =~ ^(27|28)$ && $gpu =~ ^[01]$ ]]
if [[ $which == source ]]; then [[ $label == source ]]; else [[ $which == target && $label =~ ^target[1-4]$ ]]; fi
[[ -z $(nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader) ]]
mkdir "$here/$label"; out=$here/$label
variant=${5:-baseline}; [[ $variant =~ ^(baseline|order|order_norm|ordered_math)$ ]]
cp "$here/live.py" "$here/launch.sh" "$here/cuda_order.py" "$out/"
sha256sum "$out"/{live.py,launch.sh,cuda_order.py} "$here/DEV_LOCK.json" > "$out/seal.sha256"
extra=()
if [[ $variant == ordered_math ]]; then
  cp "$here/libmport"/{special.py,refined_rng.py,libwalker_rng.so} "$out/"; sha256sum "$out"/{special.py,refined_rng.py,libwalker_rng.so} >> "$out/seal.sha256"
  for asset in special.py refined_rng.py libwalker_rng.so; do extra+=(--mount "type=bind,src=$out/$asset,dst=/experiment/$asset,readonly"); done
fi
if [[ $variant == order_norm || $variant == ordered_math ]]; then
  cp "$here"/{row_math.py,row_math.cpp,librowmath.so} "$out/"; sha256sum "$out"/{row_math.py,row_math.cpp,librowmath.so} >> "$out/seal.sha256"
  extra+=(--mount "type=bind,src=$out/row_math.py,dst=/experiment/row_math.py,readonly" --mount "type=bind,src=$out/librowmath.so,dst=/experiment/librowmath.so,readonly")
fi
if [[ $which == target ]]; then sha256sum "$here/../rng"/{walker_rng.py,walker_rng.cpp,libwalker_rng.so} "$here/../selection/walker_topk.py" >> "$out/seal.sha256"; fi
/usr/bin/time -o "$out/client.time" -f 'wall_s=%e exit=%x' docker run --rm --init --pull never --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m \
 --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges --gpus "device=$gpu" --cpuset-cpus "$core" --cpus 1 --memory 8g --pids-limit 128 \
 --mount "type=bind,src=$root/wm_h100_phase0,dst=/work,readonly" --mount "type=bind,src=$root/runs/20261127-wm-chiplet-p3-replay,dst=/reference,readonly" \
 --mount "type=bind,src=$root/runs/20261129-wm-chiplet-shared-path-validation/configs,dst=/shared/configs,readonly" \
 --mount "type=bind,src=$here/../rng,dst=/rng,readonly" --mount "type=bind,src=$here/../selection,dst=/selection,readonly" \
 "${extra[@]}" --mount "type=bind,src=$out/live.py,dst=/experiment/live.py,readonly" --mount "type=bind,src=$out/cuda_order.py,dst=/experiment/cuda_order.py,readonly" --mount "type=bind,src=$out,dst=/out" --workdir /experiment \
 --env PYTHONDONTWRITEBYTECODE=1 --env MUJOCO_GL=disable --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
 --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 --env WANDB_MODE=disabled --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
 sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879 timeout 420 /work/.envs/tdmpc2/bin/python -B -u /experiment/live.py "$which" "$variant" > "$out/console.log" 2>&1
