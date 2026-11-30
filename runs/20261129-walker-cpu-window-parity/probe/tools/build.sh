#!/usr/bin/env bash
# Compiles only the host observer and offline replay harness. Launches no simulator.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
[[ ! -e ROUND_LOCK.json ]]
g=$(realpath ../../20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2)
mkdir -p raw/observer
c++ --version > raw/observer/compiler.txt
c++ -std=c++17 -O2 -DNDEBUG -DTRACING_ON=0 -fPIC -shared \
  -I "$g/build/X86" -I "$g/src" -I "$g/ext" -I "$g/ext/softfloat" \
  -MMD -MF raw/observer/sq_probe.d tools/sq_probe.cc -lz -o raw/observer/sq_probe.so
c++ -std=c++17 -O2 -Wall -Wextra tools/test_stream.cc -lz -o raw/observer/test_stream
