#!/usr/bin/env bash
# Original setup commands for a separately authorized empty probe directory only.
# This script never starts gem5. See target_commands.sh for frozen argv; no reruns here.
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ ! -e ROUND_LOCK.json && ! -e raw/capture/149 && ! -e raw/guest ]]
mkdir -p raw/capture derived
bash tools/capture.sh > raw/capture/capture.log 2>&1
python3 -I -B tools/specialize.py
base=$(realpath ../../20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2)
g++ -std=c++17 -O2 -DNDEBUG -DTRACING_ON=0 -fPIC -shared \
  -I "$base/build/X86" -I "$base/src" -I "$base/ext" -I "$base/ext/softfloat" \
  -MMD -MF "$PWD/raw/guest/sq_probe.d" "$PWD/tools/sq_probe.cc" -lz -o "$PWD/raw/guest/sq_probe.so"
python3 -I -B tools/launch.py freeze
# Original target command (not invoked by this script):
# python3 -I -B tools/launch.py run > raw/launcher.log 2>&1
# Offline rebuild of derived q=23 results in the completed partial run:
# python3 -I -B tools/derive.py && python3 -I -B tools/stream_summary.py
