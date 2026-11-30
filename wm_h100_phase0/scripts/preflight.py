#!/usr/bin/env python3
"""Record host capabilities and anonymous access to Phase 0 assets."""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PREVIOUS = ROOT.parent.parent / "HSco-optimization"
CUDA = Path("/usr/local/cuda-12.8/bin")
NCU = str(CUDA / "ncu")
TARGETS = {
    "cosmos_repository": "https://huggingface.co/api/models/nvidia/Cosmos-Predict2.5-2B",
    "cosmos_checkpoint": "https://huggingface.co/nvidia/Cosmos-Predict2.5-2B/resolve/15a82a2ec231bc318692aa0456a36537c806e7d4/base/post-trained/81edfebe-bd6a-4039-8c1d-737df1a790bf_ema_bf16.pt",
    "tdmpc2_repository": "https://huggingface.co/api/models/nicklashansen/tdmpc2",
    "smart_releases": "https://api.github.com/repos/rainmaker22/SMART/releases",
    "prosim_demo_checkpoint": "https://drive.google.com/uc?export=download&id=1d_SyBGC8Ru-8Iw8c_JKvJ7PXZ96kGm7F",
}


def run(argv, timeout=18):
    try:
        result = subprocess.run(argv, text=True, capture_output=True, timeout=timeout)
        return {"command": argv, "returncode": result.returncode,
                "stdout": result.stdout, "stderr": result.stderr}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": argv, "returncode": None, "error": str(exc)}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def main():
    captured_at = datetime.now(timezone.utc).isoformat()
    commands = {
        "gpu_list": ["nvidia-smi", "-L"],
        "gpu_properties": ["nvidia-smi", "-q"],
        "gpu_topology": ["nvidia-smi", "topo", "-m"],
        "gpu_state": ["nvidia-smi", "--query-gpu=index,name,uuid,driver_version,memory.total,memory.used,clocks.sm,clocks.mem,power.limit,temperature.gpu,mig.mode.current,compute_mode", "--format=csv"],
        "gpu_processes": ["nvidia-smi", "--query-compute-apps=gpu_uuid,pid,used_gpu_memory", "--format=csv"],
        "cpu": ["lscpu"],
        "numa": ["numactl", "--hardware"],
        "memory": ["free", "-h"],
        "disk": ["df", "-h", str(ROOT), "/tmp"],
        "libc": ["getconf", "GNU_LIBC_VERSION"],
        "nvcc": [str(CUDA / "nvcc"), "--version"],
        "nsys": ["nsys", "--version"],
        "ncu": [NCU, "--version"],
        "docker_images": ["docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}} {{.ID}}"],
    }
    runtimes = [Path(sys.executable), Path("/usr/bin/python3.10"), Path("/opt/conda/bin/python")]
    runtimes.extend(sorted((PREVIOUS / ".cache/python").glob("*/bin/python3")))
    runtimes.extend(sorted((PREVIOUS / ".envs").glob("*/bin/python")))
    package_probe = (
        "import importlib.util,json,sys; "
        "print(json.dumps(dict(version=sys.version.split()[0], packages={n:bool(importlib.util.find_spec(n)) "
        "for n in ('torch','tensordict','numpy','dm_control','mujoco','mujoco_py','hydra','gymnasium','gym','huggingface_hub','gdown','uv','imageio','torch_geometric','transformer_engine')})))"
    )
    facts = {
        "schema_version": "1.0", "captured_at": captured_at, "host": os.uname().nodename,
        "cpu_affinity": sorted(os.sched_getaffinity(0)),
        "limits": {str(p): p.read_text().strip() for p in map(Path, (
            "/proc/self/cgroup", "/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/memory.max",
            "/sys/fs/cgroup/cpu/cpu.cfs_quota_us", "/sys/fs/cgroup/cpu/cpu.cfs_period_us",
            "/proc/driver/nvidia/params",
        )) if p.is_file()},
        "allocation": {k: os.environ.get(k) for k in (
            "CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES", "SLURM_JOB_ID", "SLURM_JOB_GPUS",
        )},
        "mps_controls_visible": any(Path("/tmp/nvidia-mps").glob("control*")),
        "executables": {k: shutil.which(k) for k in ("ffmpeg", "ffprobe", "uv", "conda", "python3.11", "docker")},
        "commands": {name: run(argv) for name, argv in commands.items()},
        "python_probes": [run([str(p), "-B", "-c", package_probe]) for p in runtimes],
    }
    write_json(ROOT / "platform/preflight.json", facts)
    print(facts["commands"]["gpu_state"]["stdout"], end="", flush=True)
    print(facts["commands"]["gpu_processes"]["stdout"], end="", flush=True)

    assets = {}
    for name, url in TARGETS.items():
        # Ignore .curlrc and use no authentication. Print no headers or redirect URLs.
        assets[name] = run(["curl", "-q", "-LsS", "-I", "--max-time", "15",
                            "-o", "/dev/null", "-w", "%{http_code} %{content_type}\n", url])
    model_api = run(["curl", "-q", "-fsS", "--max-time", "15", TARGETS["tdmpc2_repository"]])
    if model_api["returncode"] == 0:
        model = json.loads(model_api["stdout"])
        tasks = ("walker-walk", "cheetah-run", "finger-spin")
        assets["tdmpc2_release"] = {
            "revision": model.get("sha"), "gated": model.get("gated"),
            "files": [item["rfilename"] for item in model["siblings"]
                      if any(task in item["rfilename"] for task in tasks)],
        }
    else:
        assets["tdmpc2_release"] = model_api
    write_json(ROOT / "platform/asset_access.json", {"captured_at": captured_at, "results": assets})
    print(json.dumps({key: value.get("stdout", value) for key, value in assets.items()}, indent=2))


if __name__ == "__main__":
    main()
