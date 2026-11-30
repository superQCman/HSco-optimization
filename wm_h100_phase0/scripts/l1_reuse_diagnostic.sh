#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
gpu=${1:?Provide the UUID of the idle complete H100}
for task in cheetah-run finger-spin; do
    for setting in frozen near-zero; do
        epsilon=0.35
        if [[ $setting == near-zero ]]; then
            epsilon=1e-12
        fi
        bash "$phase0/scripts/l1_run.sh" "$gpu" "diagnostic-reuse-$task-$setting" \
            --task "$task" --phase counter --capture t0 --seeds 211 223 227 \
            --methods baseline adarep --repeats 1 --warmups 2 --compile --prewarm-variants \
            --epsilon0 "$epsilon" --interval 2 --alpha-delta 0.2 --alpha-l 0.2 --gamma 0.1 --window 10
    done
done
