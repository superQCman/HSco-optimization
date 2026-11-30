from ctx import *
while True:
    done=[e for e in events() if e["event"]=="finish" and e["id"]=="calibration"]
    if done:
        assert len(done)==1 and done[0]["exit_code"]==0,done
        break
    time.sleep(3)
cmd([sys.executable,"-B",R/"tools/primary.py"],cwd=R)

