#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
legacy=$(dirname -- "$(dirname -- "$phase0")")/HSco-optimization
repo="$legacy/wm_h100_phase0/sources/WorldCache"
source_sha=60a486df6d2e6d2aa3c21815895aac157a88e95d
bundle=Models/Cosmos-Predict2.5
dest="$phase0/sources/WorldCache"
deploy="$phase0/deployment/bmk-l2-cosmos-worldcache"
image='pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime'
if [[ ${1:-} == --cu128-system-python ]]; then
    image='wm-phase0-worldcache:cu128-20261124-headers'
fi

mkdir -p "$dest" "$deploy"
git -C "$repo" archive "$source_sha" "$bundle" README.md | tar -x -C "$dest"
for name in bus_terminal robot_welding; do
    for suffix in json jpg txt; do
        rel="$bundle/assets/base/$name.$suffix"
        # git archive emits LFS pointers. Use the already available author files.
        if head -c 42 "$dest/$rel" | rg -q 'version https://git-lfs.github.com/spec'; then
            expected=$(sed -n 's/^oid sha256://p' "$dest/$rel")
            actual=$(sha256sum "$repo/$rel")
            if [[ ${actual%% *} != "$expected" ]]; then
                printf 'Unverified LFS file %s\n' "$rel" >&2
                exit 2
            fi
            cp -- "$repo/$rel" "$dest/$rel"
        fi
    done
done
(cd "$dest/$bundle" && sha256sum assets/base/{bus_terminal,robot_welding}.{json,jpg,txt}) > "$deploy/SMOKE_INPUT_SHA256SUMS"
{
    printf 'worldcache_sha=%s\n' "$source_sha"
    docker image inspect "$image" --format 'image_id={{.Id}} repo_digests={{json .RepoDigests}}'
} > "$deploy/source.txt"

if [[ ${1:-} == --cu128-scope || ${1:-} == --cu128-system-python ]]; then
    wheel_arg=()
    for manifest in "$deploy/wheelhouse/"{manifest,natten_manifest,transformer_engine_manifest,torch_manifest,triton_manifest}.json; do
        if [[ -f $manifest ]]; then
            wheel_arg+=("$(python3 -B - "$manifest" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
entry = json.loads(path.read_text())
wheel = path.parent / entry["filename"]
hasher = hashlib.sha256()
with wheel.open("rb") as stream:
    for data in iter(lambda: stream.read(1024 * 1024), b""):
        hasher.update(data)
assert wheel.stat().st_size == entry["bytes"] and hasher.hexdigest() == entry["sha256"]
package = entry["filename"].partition("-")[0].replace("_", "-")
print(f"{package}=/work/deployment/bmk-l2-cosmos-worldcache/wheelhouse/{wheel.name}")
PY
)")
        fi
    done
    python3 -B "$phase0/scripts/l2_lock_scope.py" "$dest/$bundle" "$deploy/cu128_dependency_metadata.patch" "${wheel_arg[@]}"
fi

docker run --rm --pull never --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges --mount "type=bind,src=$phase0,dst=/work" \
    --mount "type=bind,src=$legacy/.cache/bin/uv,dst=/usr/local/bin/uv,ro" \
    --workdir "/work/sources/WorldCache/$bundle" --env HOME=/tmp --env UV_CACHE_DIR=/work/.cache/worldcache/uv \
    --env UV_PYTHON_INSTALL_DIR=/work/.cache/worldcache/python --env "PHASE0_WC_SCOPE=${1:-default}" \
    --env UV_PROJECT_ENVIRONMENT=/work/.envs/worldcache --env UV_HTTP_TIMEOUT=60 --env UV_HTTP_RETRIES=2 --env UV_LINK_MODE=copy \
    "$image" bash -euc '
    getconf GNU_LIBC_VERSION
    uv --version
    if [[ $PHASE0_WC_SCOPE == --cu128-scope ]]; then
        uv python install 3.10
        uv lock --python 3.10
    elif [[ $PHASE0_WC_SCOPE == --cu128-system-python ]]; then
        uv lock --python /usr/bin/python3.10 --no-python-downloads
    else
        uv lock --python /opt/conda/bin/python --no-python-downloads
    fi
    cp uv.lock /work/deployment/bmk-l2-cosmos-worldcache/uv.lock
    if [[ $PHASE0_WC_SCOPE == --cu128-system-python ]]; then
        uv sync --locked --extra cu128 --no-dev --python /usr/bin/python3.10 --no-python-downloads
        /work/.envs/worldcache/bin/python -m torch.utils.collect_env > /work/deployment/bmk-l2-cosmos-worldcache/runtime.txt
        /work/.envs/worldcache/bin/python examples/inference.py --help > /work/deployment/bmk-l2-cosmos-worldcache/inference_help.txt
    fi
'
