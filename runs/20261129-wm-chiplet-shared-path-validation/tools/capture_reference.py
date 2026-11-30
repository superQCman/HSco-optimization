"""Pinned offline GPU worker. Materialize old true operands or capture the new window."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import torch
sys.path.insert(0,"/reference/model_snapshot")
from capture_td import (
    ROOT, TDMPC2, load_cfg, make_env, run_prefix, set_seed, sha, write_json)
import capture_common_fp32 as reference
from capture_common_fp32 import CommonFP32Reference, PairedOperatorCapture, compare_passes

HERE=Path("/run-evidence")
PAST=Path("/reference")

def read(path):
    with path.open(encoding="utf8") as f:
        return json.load(f)

def initialize(case):
    assert torch.cuda.device_count()==1
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32=False
    torch.backends.cudnn.allow_tf32=False
    torch.use_deterministic_algorithms(True)
    set_seed(case["seed"])
    checkpoint=ROOT/case["checkpoint"]
    assert sha(checkpoint)==case["checkpoint_sha256"]
    cfg=load_cfg(case["task"],checkpoint,case["planner"]["compile"])
    cfg.seed=case["seed"]
    make_env(cfg)
    agent=TDMPC2(cfg)
    agent.load(torch.load(checkpoint,map_location="cpu",weights_only=True))
    return agent,cfg

class OperandCapture(PairedOperatorCapture):
    def __init__(self,agent,mode,targets,out):
        super().__init__(agent,mode)
        self.targets=targets
        self.path=out
        self.caught={}
    def execute(self,func,args,kwargs):
        event=len(self.rows)
        result=super().execute(func,args,kwargs)
        if event not in self.targets:
            return result
        assert str(func)==self.targets[event]["name"] and self.step==self.targets[event]["logical_step"]
        vals=[*[v for v in args if isinstance(v,torch.Tensor)],result]
        specs=self.targets[event]["inputs"]+self.targets[event]["outputs"]
        assert len(vals)==len(specs)
        found=[]
        for n,(tensor,spec) in enumerate(zip(vals,specs)):
            assert tensor.dtype==torch.float32
            assert list(tensor.shape)==spec["shape"] and list(tensor.stride())==spec["stride"]
            data=tensor.detach().cpu().contiguous().numpy().tobytes()
            path=self.path/f"op{event}_{n}.f32"
            with path.open("xb") as f:
                f.write(data)
            found.append({"file":path.name,"shape":spec["shape"],"sha256":hashlib.sha256(data).hexdigest(),
                          "bytes":len(data)})
        self.caught[event]={"name":str(func),"step":self.step,"tensors":found}
        return result

def old_operands():
    lock=read(HERE/"configs/ROUND_LOCK.json")
    case=read(PAST/"configs/TD_SCENARIO.json")
    history=read(PAST/"raw/P2/td_capture/trace.json")
    case["steps"]=2
    old_config=read(PAST/"configs/effective_A.json")["effective"]
    wanted={lock["npu"]["development_op"],lock["npu"]["holdout_op"],lock["cpu"]["primary_holdout"]["logical_event"]}
    published=read(PAST/"workloads/tdmpc2_adarep/logical_ir.json")
    labels={e["event_id"]:e for e in published["nodes"] if e["event_id"] in wanted}
    assert set(labels)==wanted
    dest=HERE/"raw/P2/same_trajectory_operands"
    dest.mkdir()
    agent,cfg=initialize(case)
    mode=CommonFP32Reference(old_config,case["quality"])
    sampler=OperandCapture(agent,mode,labels,dest)
    result=run_prefix(agent,cfg,case,capture=sampler,step_observer=mode.observe)
    assert set(sampler.caught)==wanted and not mode.failures
    prior={**history,"steps":history["steps"][:2]}
    compare=compare_passes(prior,result,0.,0.)
    assert compare["bitwise_rollout_match"] and not compare["monitor_differences"], compare
    write_json(dest/"identity.json",{"real_source_seed":case["seed"],"exact_prefix":compare,
          "clock_is_reference_only":True,"tensors":sampler.caught})
    print("Mounted pinned real checkpoint; exact 2-step control and 3 selected operators.",flush=True)

def heldout():
    reference.RUN=HERE
    sys.argv=[sys.argv[0],str(HERE/"raw/P2/walker_119")]
    return reference.main()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("old_operands","heldout"))
    action=parser.parse_args().action
    sys.exit({"old_operands":old_operands,"heldout":heldout}[action]())
