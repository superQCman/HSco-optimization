import json
from pathlib import Path
import numpy as np
import torch
from refined_rng import Sampler
from special import apply
p=Path('/oracle');seed=381217;r=json.loads((p/f'walker-{seed}-cuda.json').read_bytes());s=Sampler(seed);counts=[0,0,0];err=[0.,0.]
with np.load(p/f'walker-{seed}-cuda.npz') as gpu, np.load(p/f'walker-{seed}-cpu.npz') as orig:
    for row in r['rows']:
        args=[torch.empty_strided(x['tensor']['shape'],x['tensor']['stride'],dtype=getattr(torch,x['tensor']['dtype'])) if isinstance(x,dict) else x for x in row['args']];ref=gpu[row['key']];v=s.apply(row['op'],tuple(args),row['kwargs']).numpy();before=orig[row['key']];assert np.allclose(v,ref,rtol=1e-4,atol=1e-4) and bytes(s.get_state().tolist()).hex()==row['after'];counts[0]+=v.size;counts[1]+=int((before==ref).sum());counts[2]+=int((v==ref).sum());err=[max(k,float(np.abs(ref-z).max())) for k,z in zip(err,(before,v))]
torch.manual_seed(44187);x=torch.randn((256,512))*3;g=x.cuda();report=[]
for i,(base,ref) in enumerate([(x.exp(),g.exp()),(x.abs().log(),g.abs().log()),(x.tanh(),g.tanh()),(torch.nn.functional.mish(x),torch.nn.functional.mish(g))]):
    ref=ref.cpu();y=apply(i,x.abs() if i==1 else x);assert torch.allclose(y,ref,rtol=1e-4,atol=1e-4); report.append({'mode':i,'n':ref.numel(),'native_exact':int((base==ref).sum()),'port_exact':int((y==ref).sum()),'native_mae':float((base-ref).abs().double().mean()),'port_mae':float((y-ref).abs().double().mean())})
print(json.dumps({'independent_rng_seed':seed,'n_old_bitmatch_new_bitmatch':counts,'max_abs_old_new':err,'synthetic_math':report},indent=2))
