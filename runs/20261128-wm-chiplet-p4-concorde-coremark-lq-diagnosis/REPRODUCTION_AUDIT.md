# ISCA 2025 Concorde · 累计复现验收

本轮对公开 CoreMark 的队列差异取得闭环证据。作者原版制品、私有参考环境及论文数值的验收仍待完成。 [最新回放报告](phases/P4/PHASE_REPORT.md) · [完整方法及实验逐项对照](../20261128-wm-chiplet-p4-concorde-coremark-qualification/REPRODUCTION_AUDIT.md) · [论文](https://arxiv.org/html/2503.23076v1)

| 条目 | 已验证的公开证据 | 待核对 |
|---|---|---|
| 轨迹、分支预测、步幅预取、各资源解析 | 完整 CoreMark 已逐条对齐原生和 O3 的提交轨迹。已有公开流式正对照实际发出预取。940 窗口的隔离 LQ 递推复算匹配，并跟踪到 102 列融合输入。 [完整轨迹](../20261128-wm-chiplet-p4-concorde-coremark-qualification/derived/complete_trace_proof.json) · [LQ 证据](derived/verified_lq_explanation.json) · [预取正对照](../20261128-wm-chiplet-p4-concorde-dynamorio-stride/phases/P4/PHASE_REPORT.md) | 作者同版代码、分类与原模型参数的一致性。 |
| CPI、泛化及硬件排序 | 六档完整 CoreMark 的旧模型平均误差为 38.33%–43.43%。120 标签模型在本轮配对预测 −0.69%，公开 O3 为 −3.79%。双向输入替换和逐列范围已核对。 [完整 CPI](../20261128-wm-chiplet-p4-concorde-coremark-qualification/derived/coremark_holdout_summary.json) · [配对更正](phases/P4/PHASE_REPORT.md) | 约 2.03% 的条件和误差、原始 ARM N1 与 TAO，以及独立可迁移的硬件变化。 |
| 速度、训练与消融 | 既有公开百万指令速度对照分开记录首次预处理、查询和 gem5。已复做特征组、窗口长度、模型容量、训练集规模及少样本实验。 [分项速度](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) | 论文原平台的速度与大规模总成本，作者同版分布下的消融和泛化结论。 |

下一步在已冻结的公开轨迹中隔离分支特征覆盖与队列信号，按图 14 用少量校准输入验证归因是否能迁移到独立程序或区域。现有 gem5 全段与逐窗记录继续用来核对实际机制。 [阶段清单](manifest.json)
