# P0 阶段报告

状态为 `partial`。复验上一轮资产输入、环境与工作区版本。现成目标详细仿真的状态沿用母轮审计。

| 验收 | 结果 | 证据 |
|---|---|---|
| A01 | blocked | [provenance_and_policy.log](../../raw/P0/provenance_and_policy.log) · [td_source.sha256](../../environment/td_source.sha256) |
| parent-audit | pass | [CAPABILITY_MATRIX.csv](../../CAPABILITY_MATRIX.csv) · [inherit_audit_evidence.log](../../raw/P0/inherit_audit_evidence.log) |

上一轮的固定 TD 源码、依赖锁与权重指纹仍一致。阶段宿主命令墙钟之和为 0.730 s。原始输出和资源占用可按命令编号复核。[命令](../../commands.log) · [预算实耗](../../derived/BUDGET_USED.json)
