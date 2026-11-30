# P1 阶段报告

本阶段为 `partial`。冻结 16 步早期窗口、两档 SRAM、一个软件模板、FP32 功能比对和预算。合法性限声明的事件拓扑。

仅 npu_sram_bytes_per_tile 放开。A 480 KiB、B 640 KiB。两组有效配置的完整哈希由冻结入口写出。CPU 单核运行、D2D、DRAM、阵列与 FP32 数值语义固定在声明范围。 [对应材料](../../ARCHITECTURE_SPEC.md)

## 实际命令与结果

| 验收 | 结果 | 证据 |
|---|---|---|
| A02 | pass | [VARIABLE_EFFECTS.csv](../../VARIABLE_EFFECTS.csv)、[mechanism_suite.log](../../raw/P3/mechanism_suite.log)、[PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) |
| A03 | blocked | [OPERATOR_SUPPORT.csv](../../OPERATOR_SUPPORT.csv)、[ARCHITECTURE_SPEC.md](../../ARCHITECTURE_SPEC.md)、[backend_inventory.log](../../raw/P0/backend_inventory.log) |
| A04 | pass | [freeze_design_and_scope.log](../../raw/P1/freeze_design_and_scope.log)、[mechanism_suite.log](../../raw/P3/mechanism_suite.log) |

完整命令、实际返回码和原始日志索引见 [commands.log](../../commands.log)。

## 科学状态

- supported · SRAM 档位改变实际分块与搬移
- inconclusive · 目标芯片 ISA 时序与 PPA

## 成本

已计量命令墙钟之和 0.117 s，宿主命令进程 CPU 0.110 core·s，单 GPU 容器时段 0.000 s。各行 RSS 指宿主计量进程，GPU 峰值与容器进程实际 CPU 未测。实际架构详细仿真、RTL 与综合均为 0 次。详见 [预算汇总](../../derived/BUDGET_USED.json) 和 [成本流水](../../cost_ledger.csv)。

## 阻塞与下一步

- 目标 CPU 指令/CPI、FP32 阵列 RTL 和工艺参数缺失。PPA 约束和独立准确性未知。

- 先固定一个共同 FP32 执行语义并核对两个 SRAM 档的质量。保留现有硬件范围。
