#!/usr/bin/env bash
# Offline audit of this completed (blocked) round. Does not start gem5 or change the lock.
set -euo pipefail
cd -- "$(dirname -- "$0")"
P=$PWD
A=$(realpath ../../20261129-walker-cpu-window-admission/probe)

# Original execution, recorded for audit only. Do not rerun it in this archive:
# bash tools/build.sh > raw/observer/build.log 2>&1
# python3 -I -B tools/offline.py
# python3 -I -B tools/launch.py freeze
# python3 -I -B tools/launch.py run > raw/launcher.log 2>&1
# See target_commands.sh for the exact argv and ROUND_LOCK.json for the budget/caps.

# Recheck manifests, locked inputs, process/launch receipt and compute historical context.
python3 -I -B tools/verify.py | diff -u derived/readback.json -
# Verify the proposed fix against the actual embedded interpreter version with a mock m5.
/usr/bin/python3 -I -B tools/test_python38.py | diff -u derived/python38_smoke.log -
printf 'Readback and Python 3.8 smoke agree with saved evidence\n'

# Replay the independently verified cutoff through the compiled C++ accumulator again.
tmp=$(mktemp -d "$P/derived/replay.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
mapfile -t replay < <(python3 -I -B - "$A/raw/guest/identity.json" "$P/derived/preflight.json" <<'PY'
import json,sys
from pathlib import Path
identity = json.loads(Path(sys.argv[1]).read_text())
preflight = json.loads(Path(sys.argv[2]).read_text())
print(preflight['archive']['conservative_prefix_end'])
for k in ('pass1_pc','row_pc','pass2_pc'): print(identity[k])
PY
)
[[ ${#replay[@]} -eq 4 ]]
raw/observer/test_stream "$A/raw/sq23/roi_trace.bin.gz" "${replay[@]}" 23 "$tmp" | diff -u derived/offline_test.log -
for mode in disabled capped bad_open bad_write; do
  cmp "derived/offline_$mode.csv" "$tmp/offline_$mode.csv"
done
printf 'C++ offline replay matches saved aggregate counters in all four modes\n'
