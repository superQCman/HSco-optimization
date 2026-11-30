# P1 阶段报告

状态为 `partial`。冻结 Walker-walk seed 106 的 32 步窗口、两档 SRAM、共享 FP32 算术规则和阶段预算。

| 验收 | 结果 | 证据 |
|---|---|---|
| A02 | pass | [VARIABLE_EFFECTS.csv](../../VARIABLE_EFFECTS.csv) · [PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) |
| A03 | blocked | [OPERATOR_SUPPORT.csv](../../OPERATOR_SUPPORT.csv) · [equivalence.json](../../raw/P2/td_capture/equivalence.json) |
| A04 | pass | [freeze_followup_inputs.log](../../raw/P1/freeze_followup_inputs.log) · [test_mechanisms.log](../../raw/P3/test_mechanisms.log) |

两档 SRAM 使用同一 FP32 算术，产生不同的物理分块。阶段宿主命令墙钟之和为 0.180 s。原始输出和资源占用可按命令编号复核。[命令](../../commands.log) · [预算实耗](../../derived/BUDGET_USED.json)
