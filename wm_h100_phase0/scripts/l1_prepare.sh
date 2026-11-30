#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
legacy=$(dirname -- "$(dirname -- "$phase0")")/HSco-optimization/wm_h100_phase0
deploy="$phase0/deployment/bmk-l1-tdmpc2-adarep"
source_sha=332f19e4aba4bffe2dc736f45ea7f7bdc585903a
weights_rev=8fb2a82efb3bae96941da440128fe1332e4394fd
image='pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime'

mkdir -p "$phase0/sources/tdmpc2" "$phase0/checkpoints/tdmpc2" "$phase0/.envs" "$deploy"
{
    printf 'source_sha=%s\nweights_revision=%s\n' "$source_sha" "$weights_rev"
    git -C "$legacy/sources/tdmpc2" archive "$source_sha" | tar -x -C "$phase0/sources/tdmpc2"
    docker image inspect "$image" --format 'image_id={{.Id}} repo_digests={{json .RepoDigests}}'
} > "$deploy/source.txt"

if [[ ${1:-all} != env ]]; then
    for task in walker-walk cheetah-run finger-spin; do
        url="https://huggingface.co/nicklashansen/tdmpc2/resolve/$weights_rev/dmcontrol/$task-1.pt"
        file="$phase0/checkpoints/tdmpc2/$task-1.pt"
        printf '%s %s\n' "$task" "$url"
        if [[ ! -s $file ]]; then
            curl -q -fL --retry 2 --max-time 120 --progress-bar --output "$file.partial" "$url"
            mv -- "$file.partial" "$file"
        fi
    done | tee "$deploy/checkpoint_sources.txt"
    (cd "$phase0" && sha256sum checkpoints/tdmpc2/*-1.pt) > "$deploy/CHECKPOINT_SHA256SUMS"
fi

if [[ ${1:-all} != weights ]]; then
    exec 9>"$deploy/.setup.lock"
    flock 9
    if [[ -s $deploy/env.lock.txt ]]; then
        printf 'TD-MPC2 environment already verified.\n'
        exit 0
    fi
    docker run --rm --pull never --user "$(id -u):$(id -g)" --cap-drop ALL \
        --security-opt no-new-privileges --mount "type=bind,src=$phase0,dst=/work" \
        --workdir /work --env HOME=/tmp --env PIP_NO_CACHE_DIR=1 \
        "$image" bash -euc '
        python -m venv --system-site-packages .envs/tdmpc2
        python_env=.envs/tdmpc2/bin/python
        "$python_env" -m pip install --disable-pip-version-check --no-input --timeout 15 --retries 1 -r deployment/bmk-l1-tdmpc2-adarep/requirements.txt
        MUJOCO_GL=disable "$python_env" -B -c "import dm_control.suite,gymnasium,mujoco,torch,tensordict,torchrl; print(torch.__version__, torch.version.cuda, mujoco.__version__)"
        "$python_env" -m pip freeze --all > deployment/bmk-l1-tdmpc2-adarep/env.lock.txt
    '
fi
