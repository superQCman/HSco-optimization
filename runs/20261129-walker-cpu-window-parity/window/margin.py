"""Retrospective interval diagnostic. Flags use target scores only; no new predictions or labels."""
import json,sys
from pathlib import Path
import numpy as np
base=Path(__file__).resolve().parent

def check(label):
    rows=[json.loads(s) for s in (base/'source/calls.jsonl').read_text().splitlines()];out=[]
    with np.load(base/'source/selection_and_rng.npz') as ref,np.load(base/label/'selection_and_rng.npz') as live:
        for c in (r for r in rows if r['name']=='aten.topk.default'):
            prefix=f"{c['step']}_{c['ordinal']}_";scores=live[prefix+'scores'].ravel().astype(np.float64);src=ref[prefix+'scores'].ravel();bounds=(1e-4+1e-4*np.abs(scores))/(1-1e-4);assert np.all(np.abs(src-scores)<=bounds)
            indices=live[prefix+'indices'].ravel();source_ids=ref[prefix+'indices'].ravel();lo=scores-bounds;hi=scores+bounds
            groups=[]; wrong=0;unflagged=[]
            for i,id_ in enumerate(indices):
                overlap=np.flatnonzero((lo<=hi[id_])&(hi>=lo[id_]));assert id_ in overlap
                if len(overlap)>1:groups.append([int(i),len(overlap)])
                if source_ids[i]!=id_:
                    wrong+=1
                    if len(overlap)==1:unflagged.append(i)
            out.append(dict(step=c['step'],event=c['capture_event'],ambiguous_elite_slots=groups,mismatched_slots=wrong,unflagged_mismatches=unflagged,source_score_bound_met_here=True))
    return out
if __name__=='__main__':print(json.dumps(check(sys.argv[1]),indent=2))
