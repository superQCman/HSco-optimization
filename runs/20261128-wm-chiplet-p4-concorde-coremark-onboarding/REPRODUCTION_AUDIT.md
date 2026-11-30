# ISCA 2025 Concorde · 复现验收

公开 x86 层面已复做主要实验流程。本轮新增完整 CoreMark 排除、独立区间和新硬件的少量样本对照。原版代码、参考模拟器、标签和原版精度仍未取得验证。 [本轮报告](phases/P4/PHASE_REPORT.md) · [论文](https://arxiv.org/html/2503.23076v1)

| 论文范围 | 当前证据 | 尚待确认 |
|---|---|---|
| §3–4 功能、TAGE、开启步幅预取、逐资源解析 | 完整 CoreMark 已对齐原生、QEMU 和 gem5 O3。区间 TAGE 用固定顺序回放取前缀。公开浮点流正对照记录发出的预取。各资源公式、缓存、队列及 3,873 列可核对。 [轨迹](../20261128-wm-chiplet-p4-concorde-coremark-qualification/derived/complete_trace_proof.json) · [预取正对照](../20261128-wm-chiplet-p4-concorde-dynamorio-stride/phases/P4/PHASE_REPORT.md) · [LQ 机制](../20261128-wm-chiplet-p4-concorde-coremark-lq-diagnosis/REPRODUCTION_AUDIT.md) | 作者轨迹与分析维度、计数和流水线语义的同版等价。 |
| 图 5–9、14 CPI 与泛化 | 跨工作区段、队列和完整程序的对照有真实 gem5 参考。本轮 3 标签把 CoreMark 新硬件平均误差降到 12.18%，较大的周期收益仍未学准。 [本轮评分](derived/onboarding_summary.json) · [区段长度和抽样](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) | 论文 2.03% 误差、作者 ARM N1／TAO 基准与图 14 原样本尺度。 |
| 图 10 速度、图 12–13 消融和训练量 | 已用公开百万指令段区别首次预处理、固定特征查询和 gem5 计时。复做了资源、分支、延迟特征组消融与窗口长度、参数量和训练量对照。 [速度分项](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [训练量](../20261128-wm-chiplet-p4-concorde-training-scale/REPRODUCTION_AUDIT.md) | 作者原平台的速度、规模和总成本以及同分布下的消融曲线。 |
| §5.2.6、§6 占用与归因 | 公开 gem5 局部占用观察和较小 Shapley 组合已存档。 [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [归因](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) | 私有队列定义、原始配套平台及规模。 |
| 作者制品及许可 | 本轮核对到 MIT 正式论文 PDF 和自动存档 ZIP 列表。历史 ZIP 获取返回 429，本轮 ACM 页面访问返回 403，未重复访问。 [MIT 机构条目](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [历史归档状态](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) | 原始可运行代码、源码许可、权重、样本和私有周期参考。 |
