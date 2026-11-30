#!/usr/bin/env bash
set -euo pipefail
base=$(realpath ../20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2)
g++ -std=c++17 -O2 -DNDEBUG -DTRACING_ON=0 -fPIC -shared \
    -I "$base/build/X86" -I "$base/src" -I "$base/ext" -I "$base/ext/softfloat" \
    -MMD -MF environment/sq_probe.d tools/sq_probe.cc -lz -o runtime/work/sq_probe.so
sha256sum runtime/work/sq_probe.so

