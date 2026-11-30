import hashlib
import json
import sys
from pathlib import Path
import torch
sys.path.insert(0,"/reference/model_snapshot")
from capture_td import ROOT,TDMPC2,load_cfg,make_env,run_prefix,set_seed,sha,tensors
from capture_common_fp32 import CommonFP32Reference,PairedOperatorCapture,compare_passes

here=Path("/run-evidence");seed=int(sys.argv[1]); dev=seed==106
source=json.loads((here/"configs"/f"seed{seed}.json").read_bytes())
case=source["scenario"];effective=source["effective"]
dst=here/"raw/P2"/str(seed);dst.mkdir()
def save(p,obj):
    with p.open("x") as f:json.dump(obj,f,indent=2,allow_nan=False)
class Capture(PairedOperatorCapture):
    def execute(self,func,args,kwargs):
        ix=len(self.rows)
        value=super().execute(func,args,kwargs)
        if self.stage!="plan":return value
        if self.step not in self.plans:self.plans.append(self.step)
        stage=self.plans.index(self.step)
        if stage>=2 or (dev and stage):return value
        name=str(func);ln=name=="aten.native_layer_norm.default"; mul=name=="aten.mul.Tensor"
        if not (ln or mul):return value
        items=list(tensors((args,kwargs)));shape=list(items[0].shape)
        key=None
        if ln and shape in ([24,512],[512,512]):key="ln_small" if shape[0]==24 else "ln_full"
        if mul and shape==[512,101] and len(items)==2 and list(items[1].shape)==[101]:key="mul"
        if not key:return value
        counter=(self.step,key); i=self.counts.get(counter,0);self.counts[counter]=i+1
        if key=="ln_small":
            if i:return value
            n=2 if dev else (3,4)[stage]; first=0 if dev else (2,7)[stage]
        elif key=="ln_full":
            if i>=(1 if dev else 17):return value
            n=512;first=0
        else:
            if i==3:key="mul_small";n=8 if dev else (12,20)[stage];first=0 if dev else (16,64)[stage]
            elif i<(1 if dev else 3):key="mul_full";n=512;first=0
            else:return value
        cid=f"s{self.step}_e{ix}"
        tensors_out=list(tensors(value)); specs=[]
        for j,x in enumerate(items+tensors_out):
            assert x.dtype==torch.float32 and x.is_contiguous()
            raw=x.detach().cpu().contiguous().numpy()
            data=(raw[first:first+n] if raw.ndim>=2 else raw).tobytes()
            file=dst/f"{cid}_{j}.bin"
            with file.open("xb") as f:f.write(data)
            specs.append({"name":file.name,"sha256":hashlib.sha256(data).hexdigest(),"shape":list(raw.shape),"size":len(data)})
        self.selected.append({"id":cid,"step":self.step,"event":ix,"family":key,"op":name,"rows":n,"first_row":first,"files":specs})
        return value
assert torch.cuda.device_count()==1
torch.set_num_threads(1);torch.set_num_interop_threads(1)
torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
torch.use_deterministic_algorithms(True)
set_seed(seed);path=ROOT/case["checkpoint"];assert sha(path)==case["checkpoint_sha256"]
cfg=load_cfg(case["task"],path,case["planner"]["compile"]);cfg.seed=seed;make_env(cfg)
agent=TDMPC2(cfg);agent.load(torch.load(path,map_location="cpu",weights_only=True))
mode=CommonFP32Reference(effective,case["quality"])
if dev:
    prior=json.loads(Path("/prior/trace.json").read_bytes())
    base={**prior,"steps":prior["steps"][:1]}
else:
    base=run_prefix(agent,cfg,case,tiled=mode,step_observer=mode.observe)
    assert not mode.failures
mode=CommonFP32Reference(effective,case["quality"])
cap=Capture(agent,mode);cap.selected=[];cap.plans=[];cap.counts={}
actual=run_prefix(agent,cfg,case,capture=cap,step_observer=mode.observe)
par=compare_passes(base,actual,0.,0.)
assert par["pass"] and par["bitwise_rollout_match"] and not mode.failures
assert cap.plans and len(cap.selected)<= (4 if dev else 44)
save(dst/"cases.json",cap.selected);save(dst/"trajectory.json",actual)
save(dst/"identity.json",{"seed":seed,"pass":par,"plans":cap.plans,"reasons":actual["reason_counts"],"gemms":mode.count,"checkpoint":case["checkpoint_sha256"]})
print("Verified true prefixes",seed,cap.plans,len(cap.selected),actual["reason_counts"],flush=True)
