#!/usr/bin/env bash
set -euo pipefail
F=$(cd "$(dirname "$0")" && pwd -P)
R=$(cd "$F/../../.." && pwd -P)
SHARED="$R/runs/20261129-wm-chiplet-shared-path-validation"
ARCH="$SHARED/configs/CPU_QUEUE_ARCHITECTURES.json"
G="$R/runs/20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2/build/X86/gem5.fast"
IMAGE=sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879
cd "$F"
export TMPDIR="$F/build" PYTHONDONTWRITEBYTECODE=1
mkdir -p raw
case "${1:?capture, build, native or sim}" in
capture)
    test ! -e raw/source && test ! -e raw/capture.log
    [[ -z $(nvidia-smi -i 0 --query-compute-apps=pid --format=csv,noheader) ]]
    sha256sum "$F/PILOT_LOCK.json" "$F/capture.py" > CAPTURE_PRE_RUN.sha256
    TMPDIR="$F/raw" /usr/bin/time -v -o "$F/raw/capture.time" timeout --kill-after=15s 180s docker run \
      --rm --init --pull never --network none --name walker119-functional-pilot --read-only \
      --tmpfs /tmp:rw,nosuid,nodev,size=512m --user "$(id -u):$(id -g)" --cap-drop ALL \
      --security-opt no-new-privileges --gpus device=0 --cpuset-cpus 28 --memory 8g --pids-limit 128 \
      --mount "type=bind,src=$R/wm_h100_phase0,dst=/work,readonly" \
      --mount "type=bind,src=$R/runs/20261127-wm-chiplet-p3-replay,dst=/reference,readonly" \
      --mount "type=bind,src=$SHARED,dst=/shared,readonly" --mount "type=bind,src=$F,dst=/pilot" --workdir /pilot \
      --env PYTHONDONTWRITEBYTECODE=1 --env MUJOCO_GL=disable --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 \
      --env OPENBLAS_NUM_THREADS=1 --env CUDA_DEVICE_ORDER=PCI_BUS_ID --env CUBLAS_WORKSPACE_CONFIG=:4096:8 \
      --env WANDB_MODE=disabled --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
      "$IMAGE" /work/.envs/tdmpc2/bin/python -B -u /pilot/capture.py > "$F/raw/capture.log" 2>&1
    ;;
build)
    /usr/bin/time -v -o raw/stage.time taskset -c 28 python3 -I stage.py
    /usr/bin/time -v -o raw/build.time taskset -c 28 gcc -O2 -Wall -Wextra -Werror \
      -march=x86-64 -mtune=generic -mfpmath=sse -ffp-contract=off -fno-tree-vectorize -fno-stack-protector \
      -ffreestanding -fno-builtin -fno-pie -static -nostdlib -no-pie -Wl,--build-id=none \
      -I "$F/build" -o "$F/build/pilot" start.S pilot.c build/payload.S
    objdump -dw -Mintel build/pilot > build/disassembly.txt
    readelf -aW build/pilot > build/readelf.txt
    gcc -dumpfullversion > build/compiler.txt
    sha256sum PILOT_LOCK.json capture.py stage.py pilot.c start.S continuous_o3.py verify.py run.sh \
      raw/source/capture.json build/ELF_INPUTS.json build/payload.h build/payload.S build/pilot \
      "$G" "$ARCH" > PRE_RUN.sha256
    ;;
native)
    test ! -e raw/native.bin
    sha256sum -c PRE_RUN.sha256
    /usr/bin/time -v -o raw/native.time taskset -c 28 timeout --kill-after=5s 30s "$F/build/pilot" native \
      > raw/native.bin 2> raw/native.tsc
    taskset -c 28 python3 -I verify.py native
    ;;
sim)
    test -f native_checks.json
    test ! -e raw/sq32
    sha256sum -c PRE_RUN.sha256
    mkdir raw/sq32
    /usr/bin/time -v -o raw/gem5.time taskset -c 28 timeout --kill-after=15s 180s "$G" -d "$F/raw/sq32" \
      "$F/continuous_o3.py" "$ARCH" "$F/build/pilot" > raw/gem5.log 2>&1
    taskset -c 28 python3 -I verify.py paired
    ;;
*) exit 2;;
esac
