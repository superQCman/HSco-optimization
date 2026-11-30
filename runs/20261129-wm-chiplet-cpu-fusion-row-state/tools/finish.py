"""Finish the current nonoverlapping audit after the direct reference and all controls."""
from primary import wait_for
from develop import stage
from ctx import *
if __name__=="__main__":
    wait_for("score")
    cmd([sys.executable,"-B",R/"record.py","P2","trajectory","taskset","-c","27,28",sys.executable,"-B","tools/trajectory.py"],cwd=R)
    for name,file in [("markers","markers"),("costs","costs"),("figures","figures"),("audit","audit"),("delivery","report")]:
        stage(name,f"tools/{file}.py")
    for action in ("seal","check"):cmd([sys.executable,"-B",R/"tools/finalize.py",action],cwd=R)

