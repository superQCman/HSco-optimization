#!/usr/bin/env bash
set -euo pipefail
here=$(dirname "$(realpath "$0")")
# No CUDA libraries or toolkit are needed. The ctypes ABI is plain C.
"${CXX:-g++}" -std=c++17 -O3 -Wall -Wextra -Werror -fPIC -shared \
  "$here/walker_rng.cpp" -o "$here/libwalker_rng.so"
