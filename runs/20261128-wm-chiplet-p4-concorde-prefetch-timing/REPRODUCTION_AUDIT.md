# ISCA 2025 Concorde 小规模复现验收

复用公开 DynamoRIO、gem5 和论文分项方法，公开实验能复算，作者同版实验与不同程序上的绝对精度仍未达到验收。 [论文](https://arxiv.org/html/2503.23076v1)

| 目标 | 可复算的公开结果 | 待验收 |
| --- | --- | --- |
| §3–4 轨迹、TAGE、预取和分项性能 | 从归档重新解码 Dhrystone，在 Huffbench 逐条对比 1,568 次 REP 写入，修正后的顺序 TAGE 已用同一区域的公开统计验证。浮点流中开启预取的候选、命中和 O3 写返回均有记录。 [官方采集](../20261128-wm-chiplet-p4-concorde-dynamorio-huff/phases/P4/PHASE_REPORT.md) · [步幅正对照](../20261128-wm-chiplet-p4-concorde-dynamorio-stride/phases/P4/PHASE_REPORT.md) · [本轮报告](phases/P4/PHASE_REPORT.md) | 原作者的静态指令分类、顺序缓存实现和取指缓冲等机制，公开路径也仍缺统一的资源相互作用模型。 |
| §5.1 CPI 精度与泛化 | 先前 24 个已见程序换硬件点的 MAPE 为 6.43%，44 点合并留出为 42.49%。本轮独立的 Huffbench、HPCG 八点分别用两份冻结模型评分，合并 MAPE 为 1,766.73%、1,796.33%，同时保留逐配置排序。已有连续抽样、长短配对和程序少样本适配的公开实验。 [旧精度与消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [本轮留出](derived/scored_holdouts.json) · [取样和区域长度](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) | 论文约 2% 的绝对误差，原 ARM N1／TAO 同环境结果，跨程序的稳定预测。 |
| §5.1 速度与总成本 | 百万指令样本在共用特征预计算后查询 312–325 微秒，从已有规范轨迹开始首次两档预测约 115.4 秒，gem5 完整命令约 13.9 秒。 [分项成本](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) | 作者报告的同口径查询速度，以及 CPU DSE 宽范围候选数的摊销结果。 |
| §5.2、§6 消融、训练量与性能归因 | 主要特征消融、训练量、独立多种子深度、窗口、占用及 Shapley 实验已有公开数据。对预取和写队列的交叉试验进一步核对了时间边界对排序的影响。 [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [泛化](../20261128-wm-chiplet-p4-concorde-training-generalization/phases/P4/PHASE_REPORT.md) · [归因](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) | 作者的归因量和 ROB、Rename Queue 占用精度，边界及机制解释在更广程序上的有效性。 |
| 作者制品 | ISCA 2025 论文及公开机构元数据已核对，机构所列 ZIP 上次访问返回 429。 [MIT 论文条目](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [上次存档访问](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) | 可运行的作者 Concorde 实现及许可、权重、原始标签和私有时序模拟器。 |

最终用于 CPU DSE 的验收包含同一轨迹下的绝对周期、候选配置排序、瓶颈归因与总评估成本。两模型在本轮的单组明显预取收益上判断了方向，绝对精度门仍未通过。 [机器可读状态](phases/P4/phase_status.json)
