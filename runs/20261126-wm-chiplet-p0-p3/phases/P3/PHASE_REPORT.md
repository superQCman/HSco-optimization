# P3 阶段报告

本阶段为 `partial`。同一真实轨迹的两个条件性 CPU/NPU 事件展开、逐事件复核及两候选数值回放。

A 核对 971,478 个事件，B 核对 553,878 个事件。两个流对应同一真实逻辑窗口。由于功能复核失败，两项只保留 uncalibrated 条件性时延与机制差异。 [对应材料](../../P3_TD_MINIMAL_LOOP.md)

## 实际命令与结果

| 验收 | 结果 | 证据 |
|---|---|---|
| A10 | pass | [mechanism_suite.log](../../raw/P3/mechanism_suite.log) |
| A11 | pass | [mechanism_suite.log](../../raw/P3/mechanism_suite.log)、[verify_event_streams.log](../../raw/P3/verify_event_streams.log) |
| A12 | pass | [mechanism_suite.log](../../raw/P3/mechanism_suite.log)、[PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json)、[verify_event_streams.log](../../raw/P3/verify_event_streams.log) |
| A13 | pass | [verify_event_streams.log](../../raw/P3/verify_event_streams.log)、[PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) |
| A14 | pass | [mechanism_suite.log](../../raw/P3/mechanism_suite.log)、[PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json)、[equivalence.json](../../raw/P3/tiled_reference/equivalence.json) |
| A15 | pass | [mechanism_suite.log](../../raw/P3/mechanism_suite.log)、[verify_event_streams.log](../../raw/P3/verify_event_streams.log)、[PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) |
| A16 | pass | [mechanism_suite.log](../../raw/P3/mechanism_suite.log)、[verify_event_streams.log](../../raw/P3/verify_event_streams.log) |
| A17 | pass | [verify_event_streams.log](../../raw/P3/verify_event_streams.log)、[PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) |
| A18 | pass | [verify_event_streams.log](../../raw/P3/verify_event_streams.log)、[trace_audit.json](../../workloads/tdmpc2_adarep/trace_audit.json) |
| P3-real-counterfactual-quality | fail | [equivalence.json](../../raw/P3/tiled_reference/equivalence.json)、[evaluation_result.json](../../derived/candidate_A/evaluation_result.json)、[evaluation_result.json](../../derived/candidate_B/evaluation_result.json) |
| A32 | pass | [BUDGET_LOCK.yaml](../../configs/BUDGET_LOCK.yaml)、[tiled_functional_reference.log](../../raw/P3/tiled_functional_reference.log)、[PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) |

完整命令、实际返回码和原始日志索引见 [commands.log](../../commands.log)。

## 科学状态

- supported · 两个 SRAM 档在相同输入图上产生可复算的条件性事件差异
- contradicted · 原始分支序列可作为两个候选的闭环功能轨迹
- inconclusive · 模型时延准确与选型质量

## 成本

已计量命令墙钟之和 123.483 s，宿主命令进程 CPU 94.070 core·s，单 GPU 容器时段 29.071 s。各行 RSS 指宿主计量进程，GPU 峰值与容器进程实际 CPU 未测。实际架构详细仿真、RTL 与综合均为 0 次。详见 [预算汇总](../../derived/BUDGET_USED.json) 和 [成本流水](../../cost_ledger.csv)。

## 阻塞与下一步

- 两候选的闭环质量门未过，target_latency_s=null。目标服务参数均未标定。
- 闭环对调度和累加数值顺序敏感，缺乏可信的目标实现或等价映射。

- 确认共同 FP32 参考、两档闭环逐步一致与采集无扰动后，再对同一新轨迹重算两档。
