# P3 阶段报告

状态为 `passed`。共享真实轨迹的两个模型级事件回放及独立事件流复算。时延未标定。

| 验收 | 结果 | 证据 |
|---|---|---|
| A10 | pass | [test_mechanisms.log](../../raw/P3/test_mechanisms.log) |
| A11 | pass | [test_mechanisms.log](../../raw/P3/test_mechanisms.log) · [verify_event_streams.log](../../raw/P3/verify_event_streams.log) |
| A12 | pass | [test_mechanisms.log](../../raw/P3/test_mechanisms.log) · [verify_event_streams.log](../../raw/P3/verify_event_streams.log) |
| A13 | pass | [PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) · [verify_event_streams.log](../../raw/P3/verify_event_streams.log) |
| A14 | pass | [PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) · [qualification.json](../../raw/P2/td_capture/qualification.json) |
| A15 | pass | [test_mechanisms.log](../../raw/P3/test_mechanisms.log) · [PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) · [verify_event_streams.log](../../raw/P3/verify_event_streams.log) |
| A16 | pass | [test_mechanisms.log](../../raw/P3/test_mechanisms.log) · [verify_event_streams.log](../../raw/P3/verify_event_streams.log) |
| A17 | pass | [PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) · [verify_event_streams.log](../../raw/P3/verify_event_streams.log) |
| A18 | pass | [verify_event_streams.log](../../raw/P3/verify_event_streams.log) · [trace_audit.json](../../workloads/tdmpc2_adarep/trace_audit.json) |
| A32 | pass | [BUDGET_LOCK.json](../../configs/BUDGET_LOCK.json) · [BUDGET_USED.json](../../derived/BUDGET_USED.json) |
| P3-real-counterfactual-quality | pass | [equivalence.json](../../raw/P2/td_capture/equivalence.json) · [qualification.json](../../raw/P2/td_capture/qualification.json) · [PAIR_COMPARISON.json](../../derived/PAIR_COMPARISON.json) |

闭环功能门和声明模型范围内的事件守恒通过。阶段宿主命令墙钟之和为 142.689 s。原始输出和资源占用可按命令编号复核。[命令](../../commands.log) · [预算实耗](../../derived/BUDGET_USED.json)
