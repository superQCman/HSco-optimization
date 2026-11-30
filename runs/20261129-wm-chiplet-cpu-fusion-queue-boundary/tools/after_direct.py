"""Wait for the single active reference batch, then validate serially without occupying a benchmark lane."""
from prep import *
if __name__=="__main__":
    while True:
        done=[e for e in events() if e["event"]=="finish" and e["id"]=="direct"]
        if done:
            assert len(done)==1 and done[0]["exit_code"]==0,done
            break
        time.sleep(10)
    stages=[("P4","noreuse","sweep.py",["noreuse"]),("P4","entry","entry_test.py",[]),("P4","baselines","baselines.py",[]),
        ("P2","trajectory","trajectory_report.py",[]),("P4","score","score.py",[]),("P4","costs","costs.py",[]),("P4","figures","figures.py",[]),
        ("P4","audit","audit.py",[]),("P4","delivery","report.py",[])]
    for phase,k,f,args in stages:stage(phase,k,R/"tools"/f,*args)
    for action in ("seal","check"):cmd([sys.executable,"-B",R/"tools/finalize.py",action],cwd=R)

