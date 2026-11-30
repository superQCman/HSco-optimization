# ISCA 2025 Concorde 小规模复现验收

本地公开 x86 实验已覆盖论文的功能链路、CPI 与泛化、速度和特征消融。作者原版数值及用于 CPU DSE 的精度仍未验收。 [公开论文](https://arxiv.org/html/2503.23076v1)

| 论文范围 | 已实际取得的证据 | 剩余缺口 |
| --- | --- | --- |
| §3–4 轨迹、TAGE、步幅预取和各资源 | Dhrystone、Huffbench 和 HPCG 的原生轨迹已有独立比对。修正后的顺序 TAGE、开关预取、14 项资源与 3,873 列输入可追溯。本轮又对两种依赖结构计算了 12 个窗口化解析点。 [功能审计](../20261128-wm-chiplet-p4-concorde-hpcg-onboarding/REPRODUCTION_AUDIT.md) · [本轮配置](configs/GRID.json) | 作者各分项实现的逐列等价、取指缓冲与完整参数跨度。 |
| §5.1 CPI、区域长度及抽样 | 已见程序换硬件 24 点为 6.43% MAPE，44 个合并的新点为 42.49%。HPCG 本轮最好的同组绝对误差为 31.59% 和 34.39%，并保留硬件配置真值。已有区域长度、百万指令段和抽样对照。 [精度基础](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [长度与抽样](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) · [本轮结果](derived/coverage_summary.json) | 论文约 2% 的总体精度、同版 ARM N1 和 TAO、十亿指令输入的结论。 |
| 图 10、§5.2 速度和成本 | 已实际测量百万指令段冷解析、共享资源表和热查询。固定特征查询约 312–325 微秒，两档从已有规范轨迹起算的首次评估约 115.4 秒，gem5 的两档完整命令约 13.9 秒。 [分项计时](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) | 作者平台的同口径速度、大候选空间算上预计算后的摊销时间。 |
| 图 12–14 消融和泛化 | 已实际运行窗口、网络深度、特征组成和训练量对照。Dhrystone、Huffbench、HPCG 均有少标签实验。本轮等量追加 4 条的覆盖对照说明绝对误差可以改善，两个布局的队列敏感度仍远低于 gem5。 [训练量](../20261128-wm-chiplet-p4-concorde-training-generalization/REPRODUCTION_AUDIT.md) · [本轮消融](phases/P4/PHASE_REPORT.md) | 原版训练量、原版基准和稳定的跨工作负载硬件差值。 |
| §5.2.6、§6 占用和归因 | 已测公开 gem5 ROB、重命名链路占用并回放小规模 Shapley 全组合。 [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [归因](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) | 作者重命名队列的精确口径和原平台结果。 |
| 作者制品 | 公开 ISCA 正式文章、MIT 条目和作者出版列表已核查。机构 ZIP 的历史记录显示 429。 [当前核查](environment/UPSTREAM_STATUS.md) | 可合法复跑的作者代码、许可、权重、数据与原始时序参考。 |

当前阶段为 `partial`。已保存本轮可复算的对照和失败结果。 [机器可读状态](phases/P4/phase_status.json) · [清单](manifest.json)
