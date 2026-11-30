#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P); root=$(cd "$here/../../.." && pwd -P)
cpu=${1:?choose a coordinated idle CPU}; [[ $cpu == 27 || $cpu == 28 ]]
name=${2:?choose a new results directory}; [[ $name =~ ^[A-Za-z0-9_-]+$ ]]
old="$root/runs/20261129-walker-cpu-window-admission/coverage"
mkdir "$here/$name"
/usr/bin/time -o "$here/$name/resource.time" -f 'client_wall_s=%e\nclient_exit=%x' docker run --rm --init --pull never --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m \
  --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges --cpuset-cpus "$cpu" --cpus 1 --memory 8g --pids-limit 128 \
  --mount "type=bind,src=$root/wm_h100_phase0,dst=/work,readonly" \
  --mount "type=bind,src=$old,dst=/admission,readonly" \
  --mount "type=bind,src=$here,dst=/selection,readonly" --mount "type=bind,src=$here/$name,dst=/results" --workdir /selection \
  --env CUDA_VISIBLE_DEVICES='' --env PYTHONDONTWRITEBYTECODE=1 --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1 \
  sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879 timeout 60 /work/.envs/tdmpc2/bin/python -B -u /selection/verify_topk.py \
  --original /admission/native_output/events.jsonl --output /results/checks.json >"$here/$name/console.log" 2>&1
