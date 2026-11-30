#!/usr/bin/env bash
set -euo pipefail

phase0=$(cd -- "$(dirname -- "$0")/.." && pwd)
gpu=${1:?Provide the UUID of the idle complete H100}
label=${2:?Provide a new run label}
method=${3:?Select baseline or worldcache}
suite=${4:-smoke}
[[ $label =~ ^[a-zA-Z0-9_-]+$ ]]
args=()
case "$method" in
    baseline) ;;
    worldcache) args+=(--worldcache-enabled --worldcache-num-steps 35
        --worldcache-motion-sensitivity 2.0 --worldcache-flow-enabled --worldcache-flow-scale 2.0
        --worldcache-osi-enabled --worldcache-saliency-enabled --worldcache-saliency-weight 1.0
        --worldcache-dynamic-decay) ;;
    *) exit 2 ;;
esac

bundle=sources/WorldCache/Models/Cosmos-Predict2.5
samples=assets/base
runtime_env=()
if [[ ${PHASE0_L2_BASELINE_SOURCE:-} == nvidia ]]; then
    [[ $method == baseline && $suite == smoke ]]
    samples="/work/$bundle/$samples"
    bundle=sources/Cosmos-Predict2.5-NVIDIA
    native="/work/$bundle"
    runtime_env=(--env "PYTHONPATH=$native:$native/packages/cosmos-oss:$native/packages/cosmos-cuda:/work/.cache/worldcache/nvidia-native-site")
fi
relative="runs/bmk-l2-cosmos-worldcache/$label"
out="$phase0/$relative"
deploy="$phase0/deployment/bmk-l2-cosmos-worldcache"
python3 -B - "$deploy" <<'PY'
import json
import sys
from pathlib import Path

deployment = Path(sys.argv[1])
for key in ("diffusion", "vae", "text_encoder", "cosmos_guardrail", "qwen_text_guardrail", "siglip_video_guardrail"):
    record = json.loads((deployment / f"asset_{key}.json").read_text())
    if record["status"] != "verified":
        raise SystemExit(f"The {key} snapshot must pass integrity checks before GPU inference")
if not (deployment / "inference_help.txt").stat().st_size:
    raise SystemExit("The official inference CLI has not been validated")
runtime = json.loads((deployment / "runtime_validation.json").read_text())
if not runtime["cuda_bf16_flashattention_passed"] or not runtime["torchinductor_cuda_compilation_passed"]:
    raise SystemExit("CUDA runtime and its compiler must be validated before inference")
PY
python3 -B "$phase0/scripts/l2_prepare_guardrail_data.py"

input_files=("$samples/bus_terminal.json" "$samples/robot_welding.json")
entry=examples/inference.py
trace_env=()
case "$suite" in
    smoke) ;;
    pilot)
        inputs=$(python3 -B - "$phase0" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
manifest = root / "deployment/bmk-l2-cosmos-worldcache/pai_bench/pilot/prepared_inputs.json"
selected = json.loads(manifest.read_text())["pilot_samples"]
if len(selected) != 6 or len({sample["video_id"] for sample in selected}) != 6:
    raise SystemExit("The verified pilot requires six independent official inputs")
for sample in selected:
    for name, digest in ((sample["cosmos_input"], sample["cosmos_input_sha256"]),
                         (sample["image"]["local"], sample["image"]["sha256"]),
                         (sample["questions"]["local"], sample["questions"]["sha256"])):
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Pilot file failed verification: {name}")
    print(f"/work/{sample['cosmos_input']}")
PY
)
        mapfile -t input_files <<< "$inputs"
        entry=/work/scripts/l2_pilot_entry.py
        trace_env+=(--env "PHASE0_L2_PILOT_DIR=/work/$relative")
        ;;
    *) printf 'Unsupported suite %s\n' "$suite" >&2; exit 2 ;;
esac
mkdir -p -- "$(dirname -- "$out")"
mkdir -- "$out"
if [[ -f $phase0/$bundle/UPSTREAM_COMMIT ]]; then
    cp -- "$phase0/$bundle/UPSTREAM_COMMIT" "$out/source_commit.txt"
fi
exec > >(tee "$out/host.log") 2>&1
gpu_snapshot() {
    nvidia-smi -i "$gpu" --query-gpu=index,name,uuid,memory.used,utilization.gpu,temperature.gpu,clocks.sm,clocks.mem,mig.mode.current --format=csv
    nvidia-smi -i "$gpu" --query-compute-apps=pid,used_gpu_memory --format=csv
}
gpu_snapshot > "$out/gpu_before.csv"
active=$(nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader)
if [[ -n $active ]]; then
    printf 'GPU %s is in use.\n' "$gpu" >&2
    exit 2
fi
nvidia-smi -i "$gpu" --query-gpu=timestamp,memory.used,utilization.gpu,temperature.gpu,clocks.sm,clocks.mem,power.draw \
    --format=csv --loop=1 > "$out/gpu_telemetry.csv" &
telemetry_pid=$!
trap 'kill "$telemetry_pid" 2>/dev/null || true; wait "$telemetry_pid" 2>/dev/null || true; gpu_snapshot > "$out/gpu_after.csv"' EXIT
printf '%s\n' "$(date --utc --iso-8601=seconds) starting $label on $gpu"
python_args=("$entry" -i "${input_files[@]}"
    -o "/work/$relative/outputs" --inference-type image2world --model 2B/post-trained
    --resolution 704,1280 --num-output-frames 77 --num-steps 35 --seed 0 --guidance 7
    --no-disable-guardrails --no-keep-going "${args[@]}")
printf 'Arguments:'
printf ' %q' "${python_args[@]}"
printf '\n'

docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges --gpus "device=$gpu" --shm-size 2g \
    --mount "type=bind,src=$phase0,dst=/work" --workdir "/work/$bundle" \
    --mount "type=bind,src=$phase0/.cache/worldcache/guardrail-nltk,dst=/nltk-data,readonly" \
    --env HOME=/tmp --env HF_HUB_CACHE=/work/checkpoints/hub --env HF_HUB_OFFLINE=1 --env COSMOS_SMOKE=0 \
    --env COSMOS_INTERNAL=0 --env PYTHONDONTWRITEBYTECODE=1 --env OMP_NUM_THREADS=1 --env MKL_NUM_THREADS=1 \
    --env CUDA_HOME=/work/.envs/worldcache/lib/python3.10/site-packages/nvidia/cuda_nvrtc \
    --env NLTK_DATA=/nltk-data \
    --env TORCHINDUCTOR_CACHE_DIR=/work/.cache/worldcache/inductor --env TRITON_CACHE_DIR=/work/.cache/worldcache/triton "${runtime_env[@]}" "${trace_env[@]}" \
    wm-phase0-worldcache:cu128-20261124-headers /work/.envs/worldcache/bin/python -B -u "${python_args[@]}" \
    2>&1 | tee "$out/inference.log"
docker run --rm --pull never --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges --mount "type=bind,src=$phase0,dst=/work" --workdir /work \
    wm-phase0-worldcache:cu128-20261124-headers /work/.envs/worldcache/bin/python -B scripts/l2_smoke_verify.py "$relative" "$method" --suite "$suite"
printf '%s\n' "$(date --utc --iso-8601=seconds) finished $label"
