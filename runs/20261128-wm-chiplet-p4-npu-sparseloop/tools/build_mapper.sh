#!/usr/bin/env bash
set -euo pipefail
archive=$(realpath -- "$1")
tree="$2"
attempt="$3"
if [[ "$attempt" != 1 && "$attempt" != 2 ]]; then
    exit 2
fi
src="$archive/sources/timeloop-1eb0fd0a62fea1f3df4580a1b6c7ae6238772fbb"
mkdir -p "$tree"
if [[ "$attempt" == 1 ]]; then
    test ! -e "$tree/SConstruct"
    cp -a --reflink=auto "$src/." "$tree/"
else
    test -e "$tree/SConstruct"
fi
cd -- "$tree"
export PATH="$archive/sources/gcc9-bin:$PATH"
export CPLUS_INCLUDE_PATH="$archive/sources/focal-sysroot/include"
export LIBRARY_PATH="$archive/sources/focal-sysroot/lib"
export LD_LIBRARY_PATH="$archive/sources/focal-sysroot/lib"
scons --d -j1 build/timeloop-mapper
sha256sum build/timeloop-mapper build/libtimeloop-mapper.so

