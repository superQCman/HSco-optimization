"""One local bounded continuation. Wait for the owned direct run, then run the registered controls in isolation."""
from ctx import *
work=[("clean_cal","clean_cal.py",[]),("cold_rebuild","cold.py",[]),("bench_reuse","bench.py",["reuse"]),
    ("bench_noreuse","bench.py",["noreuse"]),("entry_diagnostic","entry_test.py",[]),
    ("score","score.py",[]),("costs","costs.py",[]),("delivery","deliver.py",[])]
def state(job):
    rows=[e for e in events() if e["id"]==job]
    if not rows:return "unstarted"
    if rows[-1]["event"]=="finish":return "finished" if rows[-1]["exit_code"]==0 else "failed"
    return "running"
def run():
    assert os.sched_getaffinity(0)==set(LOCK["budget"]["host_cpus"])
    # The direct parent writes the verified outer exit status after all five output checks.
    while state("direct")=="running":time.sleep(60)
    assert state("direct")=="finished"
    for job,script,args in work:
        existing=state(job)
        if existing=="finished":continue
        assert existing=="unstarted",("inspect stopped job before authorizing any new run",job,existing)
        cmd([sys.executable,"-B",R/"record.py","P4",job,sys.executable,"-B",R/"tools"/script,*args])
    print("Registered post-reference checks complete.",flush=True)
if __name__=="__main__":run()
