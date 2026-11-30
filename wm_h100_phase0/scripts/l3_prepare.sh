#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
legacy=$(dirname -- "$(dirname -- "$phase0")")/HSco-optimization/wm_h100_phase0/sources/ProSim_attachment/ProSim-main
deploy="$phase0/deployment/bmk-l3-smart-prosim"
image='wm-phase0-prosim:cu128-20261124'
mkdir -p "$deploy" "$phase0/sources/prosim" "$phase0/.envs"
cp -a -- "$legacy/." "$phase0/sources/prosim/"
(cd "$phase0/sources/prosim" && find prosim prosim_demo demo_dataset -type f -print0 | sort -z | xargs -0 sha256sum) \
    > "$deploy/PROSIM_SOURCE_AND_DEMO_SHA256SUMS"
docker image inspect "$image" --format 'image_id={{.Id}} repo_digests={{json .RepoDigests}}' > "$deploy/runtime_image.txt"

docker run --rm --pull never --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges --mount "type=bind,src=$phase0,dst=/work" \
    --workdir /work --env HOME=/tmp --env PIP_CACHE_DIR=/work/.cache/prosim/pip --env PYTHONDONTWRITEBYTECODE=1 \
    --env PIP_DEFAULT_TIMEOUT=90 --env PIP_RETRIES=5 --env PIP_RESUME_RETRIES=5 \
    --env "PHASE0_PROSIM_PROFILE=${1:-demo}" \
    "$image" bash -euc '
    env_dir=.envs/prosim-demo
    if [[ $PHASE0_PROSIM_PROFILE == full ]]; then
        env_dir=.envs/prosim
    fi
    python -m venv --system-site-packages "$env_dir"
    python_env="$env_dir/bin/python"
    "$python_env" -m pip install --disable-pip-version-check --no-input pip==25.3
    "$python_env" -m pip install --disable-pip-version-check --no-input \
        --only-binary=:all: --no-deps torch-cluster==1.6.3+pt27cu128 \
        --find-links https://data.pyg.org/whl/torch-2.7.0+cu128.html
    "$python_env" -m pip install --disable-pip-version-check --no-input \
        -r deployment/bmk-l3-smart-prosim/requirements-prosim.txt
    if [[ $PHASE0_PROSIM_PROFILE == full ]]; then
        "$python_env" -m pip install --disable-pip-version-check --no-input \
            -r deployment/bmk-l3-smart-prosim/requirements-waymo.txt
    else
        "$python_env" -m pip install --disable-pip-version-check --no-input \
            tensorflow-cpu==2.20.0 numpy==1.26.4 pandas==2.2.3 pyarrow==16.0.0 \
            simplification==0.7.10 ml-dtypes==0.5.3 geopandas==1.1.1 opencv-python==4.11.0.86
        "$python_env" -m pip install --disable-pip-version-check --no-input --no-deps \
            waymo-open-dataset-tf-2-12-0==1.6.7
    fi
    PYTHONPATH=/work/sources/prosim "$python_env" -B -c "import prosim, torch_cluster; from trajdata.dataset_specific.waymo import WaymoDataset; print(torch_cluster.__version__, WaymoDataset.__name__)"
    "$python_env" -m pip freeze --all > "deployment/bmk-l3-smart-prosim/env-${PHASE0_PROSIM_PROFILE}.lock.txt"
'
