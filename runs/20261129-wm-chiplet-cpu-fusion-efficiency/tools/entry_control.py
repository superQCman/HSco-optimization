"""Record the algebraic one-term removal before any paired entry simulation."""
from ctx import *
assert not (RAW/"diagnostic_launches.jsonl").exists()
f=OUT/"FORECAST_SEAL.json";d=read(f)["diagnostics"]
values={n:{q:d["shared"]["forecast"][q]["fused"] for q in ("4","32")} for n in d}
assert values["shared"]["4"]==values["shared"]["32"]==values["split"]["4"]
save(OUT/"ENTRY_TERM_OFF.json",{"utc":datetime.now(timezone.utc).isoformat(),"depends_on_seal":sha(f),
     "prediction":values,"meaning":"Remove only the fresh target once-per-entry term while preserving the full steady development correction; no additional model fitting or simulation."})
