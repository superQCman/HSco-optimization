# ISCA 2025 Concorde · 累计验收

公开工作区已对照论文的轨迹、解析、CPI、泛化、速度、消融和归因环节。本轮把等标签数的队列对照扩展到了从未参与本轮训练的完整 Dhrystone。现有数据仍不足以验收原版论文的精度、运行平台和代码等价。 [本轮报告](phases/P4/PHASE_REPORT.md) · [ISCA 2025 议程](https://www.iscaconf.org/isca2025/program/)

| 内容 | 可复算的公开证据 | 尚待验收 |
|---|---|---|
| 功能、TAGE、步幅预取、逐资源解析 | CoreMark 的原生和 O3 提交序列已逐条核对。顺序 TAGE 及真实开步幅预取正对照已运行。Dhrystone 两档以原生 DynamoRIO 回放结构为基础，14 个资源分项可核对。 [完整 CoreMark](../20261128-wm-chiplet-p4-concorde-coremark-qualification/derived/complete_trace_proof.json) · [预取](../20261128-wm-chiplet-p4-concorde-dynamorio-stride/phases/P4/PHASE_REPORT.md) · [本轮解析证据](derived/dhrystone_queue_mechanism.json) | 作者同版轨迹、特征和微架构语义。 |
| 图 5–9、图 14 的 CPI、长度与泛化 | 已用公开区间做精度、长度及少样本实验。本轮新测 Dhrystone 两档，配对校准把周期差误差从 9.11 降到 4.51 个百分点，其平均 CPI 误差仍为 80.44%。 [留出效果](derived/equal_queue_summary.json) · [完整 CoreMark 少样本](../20261128-wm-chiplet-p4-concorde-coremark-onboarding/REPRODUCTION_AUDIT.md) | 约 2.03% 的原版分布、同版 ARM N1/TAO、作者原样本规模。 |
| 图 10、图 12–13 的速度与消融 | 已分开量测公开百万指令轨迹的首次预处理、已准备输入查询与 gem5 端到端成本，做过特征组、训练集量与窗口长的对照。 [速度](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) | 原始平台的查询及总用时、原数据分布的消融数值。 |
| 占用和归因 | 已用公开 O3 和固定参数组核对资源指标与局部 Shapley 归因。 [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [归因](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) | 作者平台的队列定义与对应数值。 |
| 原版制品 | 本轮检查会议议程及公开检索，仍未取得可运行的作者制品。此前机构自动存档请求返回 429，已记录。 [MIT 机构条目](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [历史归档核查](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) | 作者代码及许可、权重、原标签和私有参考模拟器。 |
