#!/usr/bin/env bash
set -euo pipefail
F=$(cd "$(dirname "$0")" && pwd -P); G="$F/.."; R="$F/../../.."
P="$R/20261129-walker-cpu-window-admission/functional/start.S"
A="$R/20261129-wm-chiplet-shared-path-validation/configs/CPU_QUEUE_ARCHITECTURES.json"
GM="$R/20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2/build/X86/gem5.fast"
export PYTHONDONTWRITEBYTECODE=1
cd "$F"
case "${1:?build or run or verify}" in
 build)
   taskset -c 28 python3 -I - <<'PY'
from pathlib import Path
p=Path('../build/rng_guest.inc').read_text()
for char in ('x','y'):
    old='rng_fma(float('+char+'),';assert p.count(old)==1
    p=p.replace(old,'rng_fma(guest_unsigned_float('+char+'),')
Path('build/rng_guest.inc').write_text(p)
PY
   taskset -c 28 g++ -O3 -std=c++17 -Wall -Wextra -Werror -march=x86-64 -mtune=generic -mfpmath=sse \
      -ffp-contract=off -fno-stack-protector -ffreestanding -fno-builtin -fno-exceptions -fno-rtti -fno-pie -static -nostdlib \
      -no-pie -ffunction-sections -fdata-sections -Wl,--gc-sections,--build-id=none -I "$F/build" -I "$G/build" \
      -o build/probe "$P" probe.cc "$G/build/payload.S"
   objdump -dw -Mintel build/probe > build/disassembly.txt
   readelf -aW build/probe > build/readelf.txt
   test ! -e native.bin
   /usr/bin/time -v -o native.time taskset -c 28 timeout --kill-after=2s 10s build/probe native \
      < "$G/native/mailbox.bin" > native.bin 2> native.tsc
   taskset -c 28 python3 -I verify.py native
   taskset -c 28 python3 -I control.py
   ;;
 run)
   test ! -e sq32
   read -r wall grace < <(python3 -I -c 'import json; d=json.load(open("LOCK.json")); assert d["cpu_pin"]==28; print(d["term_s"],d["kill_after_s"])')
   sha256sum -c PRE_RUN.sha256 > PRE_RUN_VALIDATED.log
   mkdir sq32
   set +e
   /usr/bin/time -v -o sq32/resource.time taskset -c 28 timeout --kill-after="${grace}s" "${wall}s" "$GM" \
     -d "$F/sq32" "$F/control.py" "$A" "$F/build/probe" "$G/native/mailbox.bin" > sq32/console.log 2>&1
   status=$?
   set -e
   printf '%s\n' "$status" > sq32/exit_status.txt
   exit "$status"
   ;;
 verify) taskset -c 28 python3 -I verify.py paired ;;
 *) exit 2 ;;
esac
