"""Collect the benchmark host identity and designated CPU topology without inspecting other jobs."""
import platform
from ctx import *
lanes={}
for cpu in LOCK["budget"]["host_cpus"]:
    base=Path(f"/sys/devices/system/cpu/cpu{cpu}")
    vals={}
    for k in ("topology/core_id","topology/physical_package_id","topology/thread_siblings_list","cpufreq/scaling_governor"):
        f=base/k;vals[k]=f.read_text().strip() if f.is_file() else None
    lanes[cpu]=vals
assert len({(x["topology/physical_package_id"],x["topology/core_id"]) for x in lanes.values()})==2
cpu=next(l.split(":",1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines() if l.startswith("model name"))
log=(RAW/"direct_sq4/gem5.log").read_text().splitlines()
save(R/"environment/MEASUREMENT.json",{"host_name":platform.node(),"cpu":cpu,"host_kernel":platform.release(),"two_fixed_lanes":lanes,
  "gem5_version":next(l for l in log if l.startswith("gem5 version")),"gem5_sha256":sha(GEM),"target_clock_hz":read(CONF/"ARCH.json")["clock_hz"],"host_frequency_control":"unchanged; no new frequency lock","host_performance_measure":"wall on same designated lanes; not target latency"})

