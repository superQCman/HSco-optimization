#!/usr/bin/env bash
set -euo pipefail
F=$(cd "$(dirname "$0")" && pwd -P); R="$F/../../.."
P="$F/../../20261129-walker-cpu-window-admission/functional"
A="$R/runs/20261129-wm-chiplet-shared-path-validation/configs/CPU_QUEUE_ARCHITECTURES.json"
G="$R/runs/20261127-wm-chiplet-p4-baselines/sources/gem5-24.1.0.2/build/X86/gem5.fast"
CORE=${2:?explicitly coordinated CPU 27 or 28}; [[ $CORE =~ ^(27|28)$ ]]
export PYTHONDONTWRITEBYTECODE=1
cd "$F"
case "${1:?build, broker, native, freeze, sim, verify}" in
  build)
    taskset -c "$CORE" python3 -I stage.py
    taskset -c "$CORE" g++ -O3 -std=c++17 -Wall -Wextra -Werror -march=x86-64 -mtune=generic -mfpmath=sse \
      -ffp-contract=off -fno-stack-protector -ffreestanding -fno-builtin -fno-exceptions -fno-rtti -fno-pie -static -nostdlib \
      -no-pie -Wl,--build-id=none -I "$F/build" -o "$F/build/walker119" "$P/start.S" backend.cc build/payload.S
    taskset -c "$CORE" gcc -O3 -march=native -ffp-contract=off -fPIC -shared -o build/broker.so broker.c
    readelf -aW build/walker119 > build/readelf.txt
    objdump -dw -Mintel build/walker119 > build/disassembly.txt
    g++ -dumpfullversion > build/compiler.txt
    ;;
  broker) /usr/bin/time -v -o broker.time taskset -c "$CORE" timeout --kill-after=3s 30s python3 -I broker.py ;;
  native)
    test ! -e native/replay.bin
    /usr/bin/time -v -o native/replay.time taskset -c "$CORE" timeout --kill-after=3s 20s build/walker119 native \
      < native/mailbox.bin > native/replay.bin 2> native/replay.tsc
    taskset -c "$CORE" python3 -I verify.py native
    ;;
  freeze) taskset -c "$CORE" python3 -I freeze.py "$CORE" ;;
  sim)
    params=$(python3 -I -c 'import json; d=json.load(open("DEV_LOCK.json")); print(d["cpu_pin"],d["host_timeout_s"],d["post_TERM_kill_delay_s"])')
    read -r locked wall grace <<< "$params"
    [[ $CORE == "$locked" && -s native/verify.json ]]
    sha256sum -c PRE_RUN.sha256 > PRE_RUN_VALIDATED.log
    mkdir sq32
    set +e
    /usr/bin/time -v -o sq32/resource.time taskset -c "$CORE" timeout --kill-after="${grace}s" "${wall}s" "$G" \
      -d "$F/sq32" "$F/sq32.py" "$A" "$F/build/walker119" "$F/native/mailbox.bin" > sq32/console.log 2>&1
    status=$?
    set -e
    printf '%s\n' "$status" > sq32/exit_status.txt
    exit "$status"
    ;;
  verify) taskset -c "$CORE" python3 -I verify.py paired ;;
  *) exit 2 ;;
esac
