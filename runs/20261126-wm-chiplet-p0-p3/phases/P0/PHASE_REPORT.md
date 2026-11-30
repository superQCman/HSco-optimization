# P0 阶段报告

本阶段为 `partial`。工作区资产、原始证据、实际单步模型烟测。目标后端按已找到的资产核验。

三种 TD checkpoint 摘要一致，Walker 单步运行通过。H100 在当前主机直连已验证。Cosmos 核心快照与 WorldCache 源码、WorldParticle 作者代码、权重、数据与历史 CSR 证据均已登记。 [对应材料](../../ENVIRONMENT_AUDIT.md)

## 实际命令与结果

| 验收 | 结果 | 证据 |
|---|---|---|
| A01 | blocked | [manifest.json](../../manifest.json)、[td_source.sha256](../../environment/td_source.sha256)、[direct_git_provenance.log](../../raw/P0/direct_git_provenance.log) |
| P0-seed106-smoke | pass | [td_gpu_one_action.log](../../raw/P0/td_gpu_one_action.log) |
| P0-assets | pass | [CAPABILITY_MATRIX.csv](../../CAPABILITY_MATRIX.csv)、[EXISTING_EVIDENCE_INDEX.csv](../../EXISTING_EVIDENCE_INDEX.csv)、[particle_artifacts.log](../../raw/P0/particle_artifacts.log) |
| A32 | pass | [BUDGET_LOCK.yaml](../../configs/BUDGET_LOCK.yaml)、[td_gpu_one_action.log](../../raw/P0/td_gpu_one_action.log) |

完整命令、实际返回码和原始日志索引见 [commands.log](../../commands.log)。

## 科学状态

- supported · 已有单卡环境和本地 Walker 权重可执行

## 成本

已计量命令墙钟之和 24.566 s，宿主命令进程 CPU 7.830 core·s，单 GPU 容器时段 12.238 s。各行 RSS 指宿主计量进程，GPU 峰值与容器进程实际 CPU 未测。实际架构详细仿真、RTL 与综合均为 0 次。详见 [预算汇总](../../derived/BUDGET_USED.json) 和 [成本流水](../../cost_ledger.csv)。

## 阻塞与下一步

- 工作区没有 Git 元数据。
- 未发现现成的目标 CPU/NPU/D2D/DRAM 后端、RTL 或综合库。
- Cosmos＋WorldCache 的配对复用记录未建立，WorldParticle 本轮只做资产审计。

- 有可用 Git 检出时补齐工作区 commit 和 dirty patch。
