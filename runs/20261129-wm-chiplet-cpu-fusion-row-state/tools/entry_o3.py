"""Use the archived passive probes with a controlled SE argv[0]; all executable bytes and timings stay stock."""
import runpy
import sys
from pathlib import Path
if __name__=="__m5_main__":
    root=Path(__file__).resolve().parents[3]
    sys.path.insert(0,str(root/"runs/20261128-wm-chiplet-p4-concorde-speed-scale/tools"))
    import gem5_speed_roi
    build=gem5_speed_roi.build_o3
    canonical=sys.argv.pop()
    def with_argv(arch,conf,guest):
        s=build(arch,conf,guest)
        s.cpu.workload[0].executable=guest
        s.cpu.workload[0].cmd=[canonical,"gem5"]
        return s
    gem5_speed_roi.build_o3=with_argv
    runpy.run_path(str(root/"runs/20261129-wm-chiplet-joint-calibration/tools/run_o3_sq.py"),run_name="__m5_main__")
