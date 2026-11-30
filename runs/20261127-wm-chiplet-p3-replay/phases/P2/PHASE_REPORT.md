# P2 阶段报告

状态为 `passed`。同一环境的 A 轻采、A 详细采与 B 轻采通过逐步比较，输出同一真实连续轨迹及逻辑 IR。

| 验收 | 结果 | 证据 |
|---|---|---|
| A05 | pass | [qualification.json](../../raw/P2/td_capture/qualification.json) · [capture_paired_01.log](../../raw/P2/capture_paired_01.log) |
| A06 | pass | [qualification.json](../../raw/P2/td_capture/qualification.json) · [trace_audit.json](../../workloads/tdmpc2_adarep/trace_audit.json) |
| A07 | pass | [equivalence.json](../../raw/P2/td_capture/equivalence.json) · [qualification.json](../../raw/P2/td_capture/qualification.json) |
| A08 | pass | [state_manifest.json](../../workloads/tdmpc2_adarep/state_manifest.json) · [TD_SCENARIO.json](../../configs/TD_SCENARIO.json) |
| A09 | pass | [paired.json](../../raw/P2/td_capture/paired.json) · [qualification.json](../../raw/P2/td_capture/qualification.json) |

32 步范围内动作、观测、分支、回报和算子签名匹配。阶段宿主命令墙钟之和为 93.349 s。原始输出和资源占用可按命令编号复核。[命令](../../commands.log) · [预算实耗](../../derived/BUDGET_USED.json)
