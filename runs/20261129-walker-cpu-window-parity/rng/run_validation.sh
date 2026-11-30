#!/usr/bin/env bash
set -euo pipefail
here=$(dirname "$(realpath "$0")")
root=$(realpath "$here/../../..")
phase=${1:?use capture or replay}
label=${2:?provide a new attempt name}
[[ $label =~ ^attempt-[a-zA-Z0-9-]+$ ]]
image=sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879
out=$here/$label
base=(docker run --rm --init --pull never --network none --read-only
  --tmpfs /tmp:rw,nosuid,nodev,size=512m --user "$(id -u):$(id -g)" --cap-drop ALL
  --security-opt no-new-privileges --cpuset-cpus 28 --cpus 1 --memory 8g --pids-limit 128
  --mount "type=bind,src=$here,dst=/rng,readonly" --mount "type=bind,src=$out,dst=/out"
  --workdir /rng --env PYTHONDONTWRITEBYTECODE=1 --env HOME=/tmp --env MUJOCO_GL=disable
  --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 --env OPENBLAS_NUM_THREADS=1
  --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8
  --env WANDB_MODE=disabled --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1
  --ulimit fsize=16777216:16777216)
case "$phase" in
  capture)
    [[ -z $(nvidia-smi -i 0 --query-compute-apps=pid --format=csv,noheader) ]]
    mkdir "$out"
    (cd "$here" && sha256sum VALIDATION_LOCK.json walker_rng.cpp walker_rng.py libwalker_rng.so build.sh validate_rng.py run_validation.sh) > "$out/capture-inputs.sha256"
    args=(--gpus device=0
      --mount "type=bind,src=$root/wm_h100_phase0,dst=/work,readonly"
      --mount "type=bind,src=$root/runs/20261127-wm-chiplet-p3-replay,dst=/reference,readonly"
      --mount "type=bind,src=$root/runs/20261129-wm-chiplet-shared-path-validation,dst=/previous,readonly")
    python=/work/.envs/tdmpc2/bin/python
    ;;
  replay)
    [[ -d $out && ! -e $out/replay.log ]]
    (cd "$here" && sha256sum VALIDATION_LOCK.json walker_rng.cpp walker_rng.py libwalker_rng.so build.sh validate_rng.py run_validation.sh) > "$out/replay-inputs.sha256"
    args=(--env CUDA_VISIBLE_DEVICES= --env NVIDIA_VISIBLE_DEVICES=void)
    python=/opt/conda/bin/python
    ;;
  *) exit 64 ;;
esac
set +e
/usr/bin/time -o "$out/$phase.time" -f 'client_wall_s=%e\nclient_exit=%x' \
  "${base[@]}" "${args[@]}" --entrypoint /usr/bin/timeout "$image" 120 "$python" -B -u /rng/validate_rng.py "$phase" /out > "$out/$phase.log" 2>&1
status=$?
set -e
[[ $(du -sb "$out" | cut -f1) -le $((16*1024*1024)) ]]
exit "$status"
