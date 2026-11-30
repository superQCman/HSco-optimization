"""Recover exactly the first qualified Walker addmm tile from the offline reference."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, "/old/model_snapshot")
from capture_td import ROOT, TDMPC2, episode_config, load_cfg, make_env, run_prefix, set_seed, sha, torch
from capture_common_fp32 import CommonFP32Reference, PairedOperatorCapture

def read(path):
    return json.loads(Path(path).read_bytes())

class TailCapture(PairedOperatorCapture):
    def __init__(self, agent, tiled, expected, scratch):
        super().__init__(agent, tiled)
        self.expected = expected
        self.scratch = scratch
        self.proof = None

    def execute(self, func, args, kwargs):
        result = super().execute(func, args, kwargs)
        if len(self.rows) != self.expected["event_id"]:
            return result
        assert self.step == self.expected["logical_step"] and self.stage == self.expected["stage"]
        assert str(func) == self.expected["name"] == "aten.addmm.default"
        assert [self.describe(t) for t in args] == self.expected["inputs"]
        assert not kwargs
        bias, a, b = args
        data = [a[:1, :], b[:, :128], bias[:128], result[:1, :128]]
        proof = []
        for name, tensor in zip(("a", "b", "bias", "gpu_y"), data):
            output = tensor.detach().cpu().contiguous().numpy().astype("<f4", copy=False).tobytes()
            path = self.scratch / f"{name}.f32"
            with path.open("xb") as stream:
                stream.write(output)
            proof.append({"role": name, "shape": list(tensor.shape), "bytes": len(output),
                          "finite": bool(torch.isfinite(tensor).all()),
                          "sha256": hashlib.sha256(output).hexdigest()})
        assert [x["bytes"] for x in proof] == [96, 12288, 512, 512]
        assert all(x["finite"] for x in proof)
        self.proof = proof
        return result

def main():
    case = read("/old/configs/TD_SCENARIO.json")
    effective = read("/old/configs/effective_A.json")["effective"]
    expected = read("/base/configs/REAL_FRAGMENTS.json")["npu"]["node"]
    checkpoint = ROOT / case["checkpoint"]
    assert sha(checkpoint) == case["checkpoint_sha256"]
    assert torch.cuda.device_count() == 1
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.use_deterministic_algorithms(True)
    set_seed(case["seed"])
    cfg = load_cfg(case["task"], checkpoint, case["planner"]["compile"])
    cfg.seed = case["seed"]
    make_env(cfg)
    agent = TDMPC2(cfg)
    agent.load(torch.load(checkpoint, map_location="cpu", weights_only=True))
    reported = episode_config(agent, argparse.Namespace(task=case["task"], **case["controller"]),
                              case["seed"], "adarep")
    for name, value in case["planner"].items():
        assert reported["planner_eval_mode" if name == "eval_mode" else name] == value

    scratch = Path("/probe/runtime/work/tail_values")
    scratch.mkdir(mode=0o700)
    tiled = CommonFP32Reference(effective, case["quality"])
    capture = TailCapture(agent, tiled, expected, scratch)
    with torch.no_grad():
        outcome = run_prefix(agent, cfg, {**case, "steps": 1}, capture=capture, step_observer=tiled.observe)
    assert capture.proof and not tiled.failures
    old = read("/old/raw/P2/td_capture/trace.json")
    assert outcome["initial_state"] == old["initial_state"]
    step, ref = outcome["steps"][0], old["steps"][0]
    for name in ("action", "observation", "next_observation", "reward", "reason", "reference_checks"):
        assert step[name] == ref[name], f"reference prefix mismatch: {name}"
    proof = {"logical_op": expected["event_id"], "physical_compute": 85, "matched_P3_step_zero": True,
             "exact_operator_identity": capture.rows[5]["inputs"] == expected["inputs"],
             "tensor_fingerprints": capture.proof, "gpu_source_time_imported": False,
             "clock_is_reference_only": True, "gpu_name": torch.cuda.get_device_name(),
             "source_control": step["reference_checks"]}
    assert proof["exact_operator_identity"]
    with Path("/probe/derived/REAL_TENSOR_IDENTITY.json").open("x") as stream:
        json.dump(proof, stream, indent=2)
    print("Recovered checked P3 event 5 tensors for physical 84/85/86, value bytes retained temporarily only.")

if __name__ == "__main__":
    main()

