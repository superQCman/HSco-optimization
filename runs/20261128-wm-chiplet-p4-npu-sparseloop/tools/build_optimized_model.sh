#!/usr/bin/env bash
set -euo pipefail
archive=$(realpath -- "$1")
tree="$2"
test -s configs/EXACT_MASK_BUDGET_LOCK.json
mkdir "$tree"
src="$archive/sources/timeloop-1eb0fd0a62fea1f3df4580a1b6c7ae6238772fbb"
for item in src SConstruct include pat-public problem-shapes LICENSE; do
    cp -a "$src/$item" "$tree/"
done
cd -- "$tree"
export PATH="$archive/sources/gcc9-bin:$PATH"
export CPLUS_INCLUDE_PATH="$archive/sources/focal-sysroot/include"
export LIBRARY_PATH="$archive/sources/focal-sysroot/lib"
export LD_LIBRARY_PATH="$archive/sources/focal-sysroot/lib"
scons -j1 build/timeloop-model
sha256sum build/timeloop-model build/libtimeloop-model.so

