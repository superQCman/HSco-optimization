# ISCA 2025 Concorde 小规模复现验收

工作区已有可复算的公开 x86 版本。本轮完成 HPCG 稀疏矩阵向量乘的原生双轨迹和少样本适配，置换布局的绝对精度仍未通过。 [正式论文](https://arxiv.org/html/2503.23076v1) · [本轮报告](phases/P4/PHASE_REPORT.md)

| 论文范围 | 已实际执行的公开实验 | 原版或仍未达到的结论 |
| --- | --- | --- |
| §3–4 功能路径 | 公开 DynamoRIO 对 Dhrystone、Huffbench 和 HPCG 的原生轨迹已分别与独立证据对齐。修正后的顺序 TAGE 和开／关步幅预取有真实配对。14 项资源、逐窗口结果和 3,873 列输入可追溯。 [HPCG 核对](derived/native_trace_parity.json) · [早先功能审计](../20261128-wm-chiplet-p4-concorde-prefetch-timing/REPRODUCTION_AUDIT.md) | 作者原版各资源逐列等价、取指缓冲与完整参数跨度仍待验收。 |
| §5.1 精度和规模 | 24 个已见程序的换硬件点此前为 6.43% MAPE，44 个合并留出点为 42.49%。另外完成过百万指令段的长度对照、留出及抽样。 [误差和消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [长度和抽样](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) | 原版约 2% 整体误差、ARM N1、TAO 和十亿指令尺度仍缺对应证据。 |
| §5.1–5.2 速度和成本 | 百万指令段固定特征查询约 312–325 微秒，已有规范轨迹时两档首次评估约 115.4 秒，同两档 gem5 完整命令约 13.9 秒。 [计时分项](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) | 作者原平台速度和摊销后的端到端收益尚未复现。 |
| §5.2 消融和归因 | 特征、窗口、网络深度、训练量、结构占用和小规模 Shapley 全组合已实际比较。 [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [归因](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) | 原版重命名队列口径、各因素数值和不同程序的可靠排序仍有缺口。 |
| 图 14 少样本泛化 | 已在 Dhrystone、Huffbench 和 HPCG 做公开适配对照。HPCG 三标签下连续布局从 39.80% 降到 25.75%，置换布局从 41.89% 升到 50.85%。 [Dhrystone](../20261128-wm-chiplet-p4-concorde-dhr-onboarding/REPRODUCTION_AUDIT.md) · [Huffbench](../20261128-wm-chiplet-p4-concorde-huffbench-onboarding/REPRODUCTION_AUDIT.md) · [HPCG 图](derived/figure14_public_hpcg.pdf) | 作者样本量下的适配趋势、跨程序稳定误差和对硬件差值的灵敏度仍未复现。 |
| 作者制品 | 论文和 MIT 条目已取得。历史访问机构所列 ZIP 返回 429。 [MIT 条目](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [历史访问记录](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) | 可运行的作者实现、许可证、配套权重、原数据和私有仿真参考仍未取得。 |

本轮为 `partial`。CPU DSE 的候选周期差、排名、资源归因和成本仍需独立验收。 [机器可读状态](phases/P4/phase_status.json)
