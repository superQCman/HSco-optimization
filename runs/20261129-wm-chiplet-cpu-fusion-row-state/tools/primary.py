"""Advance once after development completes and verify before revealing any holdout cycles."""
from develop import stage
from ctx import *
def wait_for(name):
    while True:
        ev=events()
        ends={e["id"]:e["exit_code"] for e in ev if e["event"]=="finish"}
        for k,rc in ends.items():
            if rc:raise RuntimeError((k,rc))
        if name in ends:return
        time.sleep(4)
if __name__=="__main__":
    wait_for("build_layout")
    stage("baselines","tools/prediction.py","simple")
    stage("reuse","tools/sweep.py","reuse")
    stage("seal","tools/prediction.py","seal")
    stage("entry_control","tools/entry_control.py")
    stage("direct","tools/batch.py","direct")
    stage("noreuse","tools/sweep.py","noreuse")
    stage("entry","tools/entry_test.py")
    stage("score","tools/score.py")

