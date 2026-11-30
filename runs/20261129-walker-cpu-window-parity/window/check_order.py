"""Unseen deterministic, non-Walker operands for arithmetic unit tests. No fitting."""
import json
from pathlib import Path
import torch
from cuda_order import sum_cuda,softmax_cuda
torch.set_num_threads(1);torch.manual_seed(809221);torch.cuda.manual_seed_all(809221)
shapes=[('sum',(512,101),-1),('sum',(2,512,101),-1),('sum',(512,6),-1),('sum',(24,6),-1),('sum',(64,1),0),('sum',(3,64,6),1),('sum',(2,512,1),0),('softmax',(512,101),-1),('softmax',(1,64,8),-1),('softmax',(64,),0)];results=[]
for method,shape,dim in shapes:
    x=torch.randn(shape,dtype=torch.float32)*3.7;g=x.cuda()
    if method=='sum':ref=g.sum(dim=dim,keepdim=True).cpu();base=x.sum(dim=dim,keepdim=True);v=sum_cuda((x,[dim],True),{})
    else:ref=g.softmax(dim=dim).cpu();base=x.softmax(dim=dim);v=softmax_cuda((x,dim,False),{})
    metric=lambda t:{'bitwise':int((ref.view(torch.int32)==t.contiguous().view(torch.int32)).sum()),'max':float((t-ref).abs().max()),'mae':float((t-ref).abs().double().mean())}
    assert v.shape==ref.shape and torch.allclose(v,ref,rtol=1e-4,atol=1e-4)
    results.append({'method':method,'shape':shape,'dim':dim,'n':ref.numel(),'baseline':metric(base),'port':metric(v)})
print(json.dumps(results,indent=2))
