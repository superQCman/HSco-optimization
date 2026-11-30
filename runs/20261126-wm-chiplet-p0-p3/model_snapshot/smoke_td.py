"""P0 one-action smoke with the exact local implementation and weights."""
import importlib.metadata
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import torch

sys.path.insert(0, "/work/scripts")
from l1_episode import ROOT, Replanner, TDMPC2, load_cfg, make_env, set_seed

torch.set_num_threads(1)
torch.set_num_interop_threads(1)
torch.backends.cuda.matmul.allow_tf32 = False
torch.backends.cudnn.allow_tf32 = False
torch.use_deterministic_algorithms(True)
task, seed = "walker-walk", 106
checkpoint = ROOT / "checkpoints/tdmpc2" / f"{task}-1.pt"
cfg = load_cfg(task, checkpoint, False)
cfg.seed = seed
env = make_env(cfg)
agent = TDMPC2(cfg)
agent.load(torch.load(checkpoint, map_location="cpu", weights_only=True))
set_seed(seed)
controller = Replanner(agent, "adarep", SimpleNamespace(
    interval=2, epsilon0=0.35, alpha_delta=0.2, alpha_l=0.2, gamma=0.1, window=10))
obs = env.reset()
action, decision = controller.act(obs, 0)
obs_next, reward, done, _ = env.step(action)
assert getattr(cfg, "horizon") == 3 and cfg.episode_length == 500
assert torch.cuda.device_count() == 1 and torch.isfinite(action).all() and torch.isfinite(obs_next).all()
assert decision["reason"] == "episode_reset" and not done
assert (action.abs() <= 1).all()
print(json.dumps({
    "task": task, "seed": seed, "torch": torch.__version__, "cuda": torch.version.cuda,
    "cuda_devices": torch.cuda.device_count(), "device": torch.cuda.get_device_name(0),
    "observation": list(obs.shape), "action": list(action.shape), "reward": float(reward),
    "dm_control": importlib.metadata.version("dm-control"), "mujoco": importlib.metadata.version("mujoco"),
    "parameter_dtype": str(next(agent.model.parameters()).dtype), "decision": decision
}))
