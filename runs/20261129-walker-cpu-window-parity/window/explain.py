"""Locate actual rank -> chosen candidate in each final planning iteration."""
import json
from pathlib import Path
import numpy as np
import sys
here=Path(__file__).resolve().parent

def calc(label):
    calls=[json.loads(l) for l in (here/'source/calls.jsonl').read_text().splitlines()]
    result=[]
    with np.load(here/'source/selection_and_rng.npz') as src,np.load(here/label/'selection_and_rng.npz') as tgt:
        for k in (0,1):
            r=[x for x in calls if x['step']==k]; topks=[x for x in r if x['name']=='aten.topk.default'];b=next(x for x in reversed(r) if x['name']=='aten.index_select.default'); slotkey=f"{k}_{b['ordinal']}_indices_1"; slots=[x[slotkey].item() for x in (src,tgt)]
            oks=[]
            for a in topks:
                prefix=f"{k}_{a['ordinal']}_";indices=[x[prefix+'indices'].flatten() for x in (src,tgt)];scores=[x[prefix+'scores'].flatten() for x in (src,tgt)]
                outside=np.where(indices[0]!=indices[1])[0];full=sorted(set(indices[0])^set(indices[1]));groups=[]
                for i in outside:
                    aa,bb=[int(x[i]) for x in indices];groups.append({'position':int(i),'reference_id':aa,'target_id':bb,'source_scores':[float(scores[0][j]) for j in (aa,bb)],'live_scores':[float(scores[1][j]) for j in (aa,bb)]})
                oks.append(dict(event=a['capture_event'],different_members=list(map(int,full)),ordering_changes=groups,max_input_score_diff=float(np.abs(scores[0]-scores[1]).max()),chosen_if_final=[int(idx[slot]) for idx,slot in zip(indices,slots)] if a==topks[-1] else None))
            result.append(dict(step=k,final_slots=slots,iterations=oks))
    return result
if __name__=='__main__':print(json.dumps(calc(sys.argv[1]),indent=2))
