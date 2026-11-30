# P4 阶段报告

状态为 `partial`。完成局部实测与外部阵列对照，共消耗 24 个配置对。端到端标定继续等待目标时序依据。

| 验收项 | 结果 | 原始或派生证据 |
|---|---|---|
| A19 | pass | [CPU_FREEZE.sha256](../../calibration/CPU_FREEZE.sha256) · [NPU_FREEZE.sha256](../../calibration/NPU_FREEZE.sha256) · [TRACE_SUPPORT_AND_ADMISSION.json](../../derived/TRACE_SUPPORT_AND_ADMISSION.json) |
| A20 | pass | [TRACE_SUPPORT_AND_ADMISSION.json](../../derived/TRACE_SUPPORT_AND_ADMISSION.json) · [PARAMETER_SUPPORT.md](../../PARAMETER_SUPPORT.md) |
| A21 | pass | [CPU_VALIDATION_DEV.json](../../derived/CPU_VALIDATION_DEV.json) · [NPU_ALIGNMENT_DEV.json](../../derived/NPU_ALIGNMENT_DEV.json) · [SIMULATOR_ALIGNMENT.md](../../SIMULATOR_ALIGNMENT.md) |
| P4_CPU_DEVELOPMENT | fail | [CPU_VALIDATION_DEV.json](../../derived/CPU_VALIDATION_DEV.json) · [VALIDATION_DEV.md](../../VALIDATION_DEV.md) |
| P4_PHYSICAL_NPU_AND_LINKS | blocked | [NPU_ALIGNMENT_DEV.json](../../derived/NPU_ALIGNMENT_DEV.json) · [SIMULATOR_ALIGNMENT.md](../../SIMULATOR_ALIGNMENT.md) |
| P4_JOINT_TIMING | blocked | [TRACE_SUPPORT_AND_ADMISSION.json](../../derived/TRACE_SUPPORT_AND_ADMISSION.json) · [VALIDATION_DEV.md](../../VALIDATION_DEV.md) |
| A32 | pass | [BUDGET_LOCK.json](../../configs/BUDGET_LOCK.json) · [BUDGET_USED.json](../../derived/BUDGET_USED.json) |

[标定报告](../../CALIBRATION_REPORT.md) · [开发集验证](../../VALIDATION_DEV.md) · [成本流水](../../cost_ledger.csv)
