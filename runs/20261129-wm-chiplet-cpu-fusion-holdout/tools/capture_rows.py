"""Read the selected complete rows at the real ATen boundary during two live Walker steps."""
import hashlib
import json
import sys
from pathlib import Path
import torch

sys.path.insert(0, "/reference/model_snapshot")
from capture_td import ROOT, TDMPC2, load_cfg, make_env, run_prefix, set_seed, sha, tensors
from capture_common_fp32 import CommonFP32Reference, PairedOperatorCapture, compare_passes

run = Path("/run-evidence")
seed = int(sys.argv[1])
cfg = json.loads((run/"configs"/f"seed{seed}.json").read_text())
lock = json.loads((run/"configs/ROUND_LOCK.json").read_text())
targets = {x["event"]:x for x in lock["cases"] if x["seed"]==seed}
target_dir = run/"raw/P2"/str(seed)
target_dir.mkdir()
class Rows(PairedOperatorCapture):
    def execute(self, func, args, kwargs):
        i = len(self.rows)
        result = super().execute(func,args,kwargs)
        if i not in targets:
            return result
        case = targets[i]
        node = cfg["nodes"][str(i)]
        assert self.step==node["logical_step"] and str(func)==node["name"]
        t = list(tensors((args,kwargs))) + list(tensors(result))
        spec = node["inputs"] + node["outputs"]
        assert len(t)==len(spec)
        start,n = case["first_row"],case["rows"]
        records = []
        for j,(value, desc) in enumerate(zip(t,spec)):
            assert list(value.shape)==desc["shape"] and list(value.stride())==desc["stride"] and value.storage_offset()==desc["storage_offset_elements"] and value.dtype==torch.float32
            original = value.detach().cpu().contiguous().numpy()
            crop = original[start:start+n] if original.ndim>=2 else original
            assert original.ndim<2 or len(crop)==n
            filename=f"{case['id']}_{j}.f32"
            buf=crop.tobytes()
            with (target_dir/filename).open("xb") as fd:
                fd.write(buf)
            records.append({"name":filename,"original_shape":list(original.shape),"original_sha256":hashlib.sha256(original.tobytes()).hexdigest(),
                            "saved_shape":list(crop.shape),"sha256":hashlib.sha256(buf).hexdigest()})
        self.selected[case["id"]]={"event_id":i,"step":self.step,"family":case["family"],"records":records}
        return result

assert torch.cuda.device_count()==1
torch.set_num_threads(1)
torch.set_num_interop_threads(1)
torch.backends.cuda.matmul.allow_tf32=False
torch.backends.cudnn.allow_tf32=False
torch.use_deterministic_algorithms(True)
case={**cfg["scenario"],"steps":2}
set_seed(seed)
checkpoint=ROOT/case["checkpoint"]
assert sha(checkpoint)==case["checkpoint_sha256"]
net_cfg=load_cfg(case["task"],checkpoint,case["planner"]["compile"])
net_cfg.seed=seed
make_env(net_cfg)
agent=TDMPC2(net_cfg)
agent.load(torch.load(checkpoint,map_location="cpu",weights_only=True))
mode=CommonFP32Reference(cfg["effective"],case["quality"])
cap=Rows(agent,mode)
cap.selected={}
actual=run_prefix(agent,net_cfg,case,capture=cap,step_observer=mode.observe)
compare=compare_passes(cfg["baseline"],actual,0.,0.)
assert compare["pass"] and compare["bitwise_rollout_match"] and not mode.failures
assert set(cap.selected)=={v["id"] for v in targets.values()}
with (target_dir/"identity.json").open("x") as fd:
    json.dump({"seed":seed,"checkpoint_sha256":case["checkpoint_sha256"],"prefix":compare,"tensors":cap.selected},fd,indent=2)
print("Exact real prefix, inputs and outputs",seed,sorted(cap.selected),flush=True)
