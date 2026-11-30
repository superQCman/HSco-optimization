# P4 开源方案基线复核

从本工作区根目录查看 [命令记录](commands.log)、[输入冻结](configs/BASELINE_CASES.json) 和 [阶段报告](phases/P4/PHASE_REPORT.md)。历史命令保留本轮的执行记录。新的试验先冻结其预算，并使用新的输出目录。

作者用例的原始输入为 [表 7 制品](sources/micro22-sparseloop-artifact-de0374aa00fdf23c1fe5b0715ceb1cbada6d9661/workspace/2022.micro.artifact/evaluation_setups/table7_eyeriss_setup/ref_outputs/alexnet_conv1/aggregated_input.yaml)，原始输出为 [表 7 参考统计](sources/micro22-sparseloop-artifact-de0374aa00fdf23c1fe5b0715ceb1cbada6d9661/workspace/2022.micro.artifact/evaluation_setups/table7_eyeriss_setup/ref_outputs/alexnet_conv1/output/timeloop-model.stats.txt)。本轮生成 [作者用例统计](raw/P4/sparseloop_output/timeloop-model.stats.txt) 和 [真实片段统计](raw/P4/npu_fragment_output/timeloop-model.stats.txt)。

下面的复核只读现有记录。

~~~sh
python3 -B - <<'PY'
from pathlib import Path
import json
import runpy

run = Path("runs/20261127-wm-chiplet-p4-baselines")
checks = runpy.run_path(str(run / "tools/check_baseline.py"))
for name in ("sparseloop", "npu_fragment"):
    current = checks[f"verify_{name}"]()
    stored = json.loads((run / "derived" / f"{name}_comparison.json").read_text())
    assert current == stored
    assert current["status"] == "passed"
    print(name, current["status"])
PY
~~~

gem5 的已编译对象在本轮 sources/gem5-24.1.0.2/build/X86，完整构建日志包含停止位置。首轮目录偏差的保留证据在 environment/early-gem5-build。[读取构建日志](raw/P4/gem5_build_isolated.log)
