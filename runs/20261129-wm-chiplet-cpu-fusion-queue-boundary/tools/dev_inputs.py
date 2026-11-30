from ctx import *
import shutil
p=RUNS/"20261129-wm-chiplet-cpu-fusion-efficiency"
original=p/"raw/P2/106"
registered=read(p/"manifest.json")["retained_file_sha256"]
for f in original.iterdir():
    assert f.is_file() and sha(f)==registered[str(f.relative_to(p))]
shutil.copytree(original,P2/"106")
save(OUT/"DEV_INPUT_LINEAGE.json",{"seed":106,"original":str(original.relative_to(ROOT)),"pins":pins(sorted(original.iterdir())),"charge_job":"capture_dev","cost_source":str((p/"cost_ledger.csv").relative_to(ROOT))})

