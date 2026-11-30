"""Own the registered development queue and check the factorial producer first."""
from ctx import *
def stage(name,*args):
    cmd([sys.executable,"-B",R/"record.py","P4",name,"taskset","-c",",".join(map(str,LOCK["budget"]["host_cpus"])),sys.executable,"-B",*args],cwd=R)
def main():
    while True:
        finished=[e for e in events() if e["event"]=="finish" and e["id"]=="factorial_cal"]
        if finished:
            assert finished[0]["exit_code"]==0
            break
        time.sleep(3)
    stage("calibration","tools/batch.py","cal")
    stage("cold_rebuild","tools/cold.py")
    stage("build_layout","tools/layout.py","build")
if __name__=="__main__":main()

