"""Resume only after a new explicit user request; reject recycled processes or another boot."""
from park_current import identify,info
from ctx import *
import signal
def main():
    assert sys.argv[1:]==["resume_after_explicit_request"]
    pause=read(R/"environment/PAUSE_RECEIPT.json");stamp=R/"environment/RESUME_RECEIPT.json"
    assert not stamp.exists()
    now_boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    assert read(R/"environment/PAUSE_BOOT.json")["boot_id"]==now_boot
    for z in pause["jobs"]:
        proc=Path("/proc")/str(z["pid"]);state=info(proc)
        assert identify(proc)==z["role"] and state["start_ticks"]==z["start_ticks"] and state["state"] in ("T","t")
    mark=time.monotonic_ns()
    save(stamp,{"utc":datetime.now(timezone.utc).isoformat(),"monotonic_ns":mark,"pause_s":(mark-pause["monotonic_ns"])/1e9,"resumed_roles":[z["role"] for z in pause["jobs"]],"boot_id":now_boot})
    for z in sorted(pause["jobs"],key=lambda k:not k["role"].startswith("direct_sq")):
        os.kill(z["pid"],signal.SIGCONT)
if __name__=="__main__":main()

