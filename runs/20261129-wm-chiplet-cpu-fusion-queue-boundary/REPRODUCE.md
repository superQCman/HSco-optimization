# 复核 Walker 139 的 CPU 消融

在本运行目录执行下列只读复核。公布的结果包含原始目标周期、同一工作区内的固定源码与权重摘要、预测生成顺序和独立计费。命令需要项目已有的系统 Python、jsonschema、Poppler 及原项目运行目录。

```bash
taskset -c 27,28 /usr/bin/python3 -B tools/audit.py --check
/usr/bin/python3 -B tools/finalize.py check
```

第一条从五个原始参考的起止 tick、冻结的各模型预测和各次实测账本重算。第二条核对整份归档、输入和封存摘要。正式预测和参考使用只增写的证据文件。重新采集时需建立独立的兄弟运行目录并冻结新的场景、配置和预算。

| 过程 | 实际入口及证据 |
|---|---|
| 冻结原始资产、配置和工作边界 | [start.py](tools/start.py) · [ROUND_LOCK.json](configs/ROUND_LOCK.json) · [manifest.start.json](manifest.start.json) |
| 新 Walker 真实数据与本地 H100 功能配对 | [capture_seed.sh](tools/capture_seed.sh) · [raw/P2/139](raw/P2/139) |
| 编译两套相同算子代码、测开发标定 | [prep.py](tools/prep.py) · [raw/P4](raw/P4) |
| 准备 QEMU 与离线解码轨迹、建模、封存、独立完整仿真 | [primary.py](tools/primary.py) · [FORECAST_SEAL.json](derived/FORECAST_SEAL.json) |
| 移除组件、计分、绘图、独立复算 | [after_direct.py](tools/after_direct.py) · [六页图](derived/CPU_ABLATION_CN.pdf) |
| 所有测量的命令、每档 gem5 参数和耗时 | [commands.log](commands.log) · [launches.jsonl](raw/P4/launches.jsonl) · [cost_ledger.csv](cost_ledger.csv) |

[全部候选点](derived/POINTS.csv) · [逐对分类](derived/PAIRS.csv) · [配对收益和退化](derived/PAIRED_ABLATIONS.csv) · [完整报告](phases/P4/PHASE_REPORT.md)

