# P2 阶段报告

本阶段为 `partial`。H100 Walker-walk seed 106 真连续轨迹和 55 类 ATen 的逻辑 IR。

16 个连续控制步、27,866 次 ATen 调用。初次规划 1，偏差重规划 14，复用 1。参考采集配对动作、观测、回报和分支一致。 [对应材料](../../workloads/tdmpc2_adarep/DYNAMICITY_EVIDENCE.md)

## 实际命令与结果

| 验收 | 结果 | 证据 |
|---|---|---|
| A05 | pass | [trace_audit.json](../../workloads/tdmpc2_adarep/trace_audit.json)、[td_source_historical_hash.log](../../raw/P0/td_source_historical_hash.log)、[td_paired_capture.log](../../raw/P2/td_paired_capture.log) |
| A06 | pass | [trace_audit.json](../../workloads/tdmpc2_adarep/trace_audit.json)、[semantic_trace.jsonl](../../workloads/tdmpc2_adarep/semantic_trace.jsonl)、[derive_real_ir.log](../../raw/P2/derive_real_ir.log) |
| A07 | fail | [paired.json](../../raw/P2/td_capture/paired.json)、[equivalence.json](../../raw/P3/tiled_reference/equivalence.json) |
| A08 | pass | [state_manifest.json](../../workloads/tdmpc2_adarep/state_manifest.json)、[TD_SCENARIO.json](../../configs/TD_SCENARIO.json) |
| A09 | pass | [paired.json](../../raw/P2/td_capture/paired.json)、[PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) |

完整命令、实际返回码和原始日志索引见 [commands.log](../../commands.log)。

## 科学状态

- supported · 本次轨迹实际出现偏差重规划和计划复用
- not_observed · 计划耗尽和非有限监控触发
- contradicted · 原始 H100 与分块参考语义轨迹可复用

## 成本

已计量命令墙钟之和 21.627 s，宿主命令进程 CPU 8.450 core·s，单 GPU 容器时段 13.007 s。各行 RSS 指宿主计量进程，GPU 峰值与容器进程实际 CPU 未测。实际架构详细仿真、RTL 与综合均为 0 次。详见 [预算汇总](../../derived/BUDGET_USED.json) 和 [成本流水](../../cost_ledger.csv)。

## 阻塞与下一步

- 源采集精确复现。闭环分块参考在 3 步开始超容差，源分支复用不通过。

- 在下一轮预算内用两候选共同的分块功能语义采一次原生连续轨迹，保留未观察到的分支。
