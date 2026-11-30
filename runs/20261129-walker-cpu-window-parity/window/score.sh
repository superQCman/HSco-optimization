#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P); root=$(cd "$here/../../.." && pwd -P); label=${1:?source or targetN}; [[ $label =~ ^(source|target[1-4])$ ]]
a=/repo/runs/20261129-walker-cpu-window-parity/window; score=$([ "$label" = source ] && printf source || printf '%s/%s' "$a" "$label")
docker run --rm --init --pull never --network none --read-only --cpuset-cpus "${2:-28}" --cpus 1 --memory 2g --pids-limit 32 --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
 --mount "type=bind,src=$here,dst=$a,readonly" --mount "type=bind,src=$root/runs/20261129-wm-chiplet-shared-path-validation,dst=/repo/runs/20261129-wm-chiplet-shared-path-validation,readonly" \
 --env OPENBLAS_NUM_THREADS=1 --env OMP_NUM_THREADS=1 sha256:aae95547d2441094f229c6c981cbcd506d1695b7c53dc7d394bbb0e5d4961879 /opt/conda/bin/python -I -B "$a/score.py" "$score"
