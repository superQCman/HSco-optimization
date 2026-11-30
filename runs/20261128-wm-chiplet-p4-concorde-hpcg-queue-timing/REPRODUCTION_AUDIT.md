# Concorde 小规模复现验收更新

当前验收以独立留出集的 CPI 平均绝对百分比误差 **≤5%** 为准。作者的精度、工作负载和微架构继续保留为论文对照。CPU 的模型用于候选筛选前，仍需用同一有效配置验证周期、收益幅度和排序。 [验收定义](configs/CPI_ACCEPTANCE.json) · [论文](https://arxiv.org/html/2503.23076v1) · [此前逐项验收](../20261128-wm-chiplet-p4-concorde-cross-program-ablations/REPRODUCTION_AUDIT.md)

| 内容 | 累计证据 | 当前验收状态 |
| --- | --- | --- |
| TAGE、预取、逐资源解析 | TAGE 及开启步幅预取已用公开工具实际执行，14 组资源周期可追溯。本轮另核对了 Load Queue 的 51 个窗口及其 101 列分布编码。 [既有功能与资源审计](../20261128-wm-chiplet-p4-concorde-cross-program-ablations/REPRODUCTION_AUDIT.md) · [本轮原始计时](derived/paired_queue_timing.json) | 已验证本地公开路径。 |
| CPI 与泛化 | 此前做过独立程序、输入、硬件和少样本对照。本轮两档诊断 CPI 误差为 47.06%，模型严重低估队列收益，训练中已有同样的两档容量。 [实验结果](phases/P4/PHASE_REPORT.md) | 5% 的独立验收结论仍缺。 |
| 速度与首次成本 | 已实测公开百万指令区段的预计算后单次查询、首次生成和同核 gem5 参考。 [速度实测](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) | 已验证本地测量路径，论文平台的速度结果仍待对照。 |
| 图 11–14、式 8 | 图 11 新增两档 20,199 条指令的宏指令与微操作时延对照。图 12 的消融、训练规模和跨程序试验已有归档。本轮沿用式 8 比较两个融合输入分项，输出在每个模型上都可重算。 [本轮时延对照](derived/paired_queue_timing.json) · [归因](derived/model_response_summary.json) · [前轮精度与消融](../20261128-wm-chiplet-p4-concorde-cross-program-ablations/phases/P4/PHASE_REPORT.md) | 原样本的误差分布和原平台仍待对照。 |
| 原作者制品 | 作者代码与许可、权重、原始数据、私有时序参考和 ARM N1／TAO 对照尚不可用。机构条目和获取记录已保留。 [MIT 机构条目](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [获取记录](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) | 原制品验证受阻，公开复现实验继续。 |
