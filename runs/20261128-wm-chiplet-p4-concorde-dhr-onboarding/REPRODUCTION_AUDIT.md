# ISCA 2025 Concorde 小规模复现

| 论文条目 | 当前工作区的证据 | 验收缺口 |
| --- | --- | --- |
| §3–4 运行路径、TAGE、预取、各资源分析 | 已验证公开 x86 功能轨迹、TAGE 和开启步幅预取。ROB、访存队列、缓存和执行窗口有解析证据。Dhrystone 的整数除法内部条件分支与两份提交记录对齐。 [分项与原作者差距](../20261128-wm-chiplet-p4-concorde-dhr-transfer/REPRODUCTION_AUDIT.md) | 作者 DynamoRIO 与特征实现尚未逐列等价，取指缓冲数量与 MSHR 尚未在当前解析和仿真链路共同验收。 |
| 图 5–9 CPI、泛化、轨迹长度、TAO 和抽样 | 已做不同程序和硬件的留出、长短段和等概率抽样。Dhrystone 的两个候选有真实 O3 参考，零标签排序 23/30、两档误差均不超过 5% 且排序正确为 3/30。 [长短对照](../20261128-wm-chiplet-p4-concorde-length-accuracy/phases/P4/PHASE_REPORT.md) · [双档对照](../20261128-wm-chiplet-p4-concorde-dhr-transfer/phases/P4/PHASE_REPORT.md) | 原 N1/TAO 和十亿指令数据上的结论仍缺同版参考。 |
| 图 10–13 推理速度、预处理、消融和训练量 | 已按公开规模执行温查询、冷解析、gem5 计时和共享表预计算。已有窗口宽度、网络大小、特征组成及训练量对照。 [速度](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [训练量](../20261128-wm-chiplet-p4-concorde-training-generalization/phases/P4/PHASE_REPORT.md) | 原平台的绝对速度、精度和规模仍待复现。 |
| 图 14 少样本适配 | 用一个来源完全可追溯的 Dhrystone 归档标签重训 30 组。百万指令段的整段 CPI 中位误差下降，整段排序与两档差距的估计未改善。已另测短归档位置后的 8 段和 28 个其他程序的保持情况。 [本轮报告](phases/P4/PHASE_REPORT.md) | 仍是同一个高度重复的公开程序。作者的适配曲线、基准误差和训练规模未复现。 |
| 其他结构指标与资源归因 | 已测量实际 gem5 ROB 和重命名链路占用，复做小规模 Shapley 全组合并报告不支持的变量。 [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [归因](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) | 原 Rename Queue 定义、MSHR 和原平台精确结果尚未取得。 |
| 同版制品 | 正式论文与机构元数据可查。历史官方 ZIP 请求返回 429。当前实验复用了授权工作区的本地制品。 [上游](../20261128-wm-chiplet-p4-concorde-phase-coverage/environment/UPSTREAM_METADATA.md) · [本轮清单](manifest.json) | 作者源码及许可证、配套权重、原始标签与模拟器尚待核查。 |
