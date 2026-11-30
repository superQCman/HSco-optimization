"""Record only public CPU properties, versions and the two benchmark affinity lanes."""
import platform
from ctx import *
from collections import Counter
def collect():
    root=Path("/sys/devices/system/cpu");lanes=LOCK["budget"]["host_cpus"]
    cores={}
    for cpu in lanes:
        p=root/f"cpu{cpu}";stats={}
        for k in ("topology/physical_package_id","topology/core_id","topology/thread_siblings_list","cpufreq/scaling_governor"):
            if (p/k).is_file():stats[k]=(p/k).read_text().strip()
        cores[cpu]=stats
    text=(RAW/"cal_sq4/gem5.log").read_text().splitlines()
    version=next(l for l in text if "gem5 version" in l)
    name=next(l.split(":",1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines() if l.startswith("model name"))
    built=[read(P2/str(seed)/"identity.json") for seed in (106,137)]
    save(R/"environment/benchmark.json",{"host":os.uname().nodename,"linux_kernel":os.uname().release,
        "cpu_model":name,"physical_cpu_lanes":cores,"gem5":version,"installed_gem5_sha256":sha(GEM),
        "python":platform.python_version(),"gxx":cmd(["g++","-dumpfullversion"],text=True,capture_output=True).stdout.strip(),
        "training_and_holdout_identity":[{"seed":z["seed"],"checkpoint":z["checkpoint"],"bitwise_match":z["pass"]["bitwise_rollout_match"]} for z in built],
        "benchmark_start_order":["taskset -c 27,28 /usr/bin/python3 -B record.py P4 direct /usr/bin/python3 -B tools/o3_batch.py direct",
           "taskset -c 27,28 /usr/bin/python3 -B tools/after_direct.py > raw/P4/continuation.log 2>&1"],
        "order_scope":"Second command waits for the first command's verified return code before starting isolated comparisons."})
if __name__=="__main__":collect()
