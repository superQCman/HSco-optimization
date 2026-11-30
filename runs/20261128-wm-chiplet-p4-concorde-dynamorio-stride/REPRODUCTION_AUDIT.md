# Concorde 小规模复现总览

当前状态为部分复现。公开对照覆盖论文的主要实验协议，使用固定 x86 轨迹、公开工具和公开 gem5 标签。论文的原环境数值及两项公开计时不足仍需验证。 [论文 §3–6](https://arxiv.org/html/2503.23076v1#S3)

| 目标 | 已完成的公开对照 | 未通过或缺失 |
| --- | --- | --- |
| 官方轨迹、TAGE 和资源分析 | Dhrystone 原始归档可在新目录重解，转换后流解压字节一致。Huffbench 测量区对齐 96,001 条实际取指和 33,283 次访存，六条 REP 指令写入 1,568 次。顺序 TAGE、独立资源窗和模型输入均可复算。 [Dhrystone 和 Huffbench](../20261128-wm-chiplet-p4-concorde-dynamorio-huff/phases/P4/PHASE_REPORT.md) | 作者原版静态分类、顺序功能模拟器和参考标签尚未取得。 |
| 步幅预取机制与总周期 | 浮点流解析出 356 个候选和 92 次命中，与公开 gem5 O3 的候选、有效计数一致。两个轨迹工具的分项表全等。Huffbench 的解析插入与 O3 发出有差异。 [浮点流](phases/P4/PHASE_REPORT.md) · [Huffbench 计数](../20261128-wm-chiplet-p4-concorde-dynamorio-huff/derived/huff_analysis_comparison.json) | 浮点流的解析下界与 O3 周期方向相反。Huffbench 请求模型仍需对齐。 |
| CPI 精度、未见配置和程序 | 24 个已见程序换硬件的公开点 MAPE 6.43%，44 个留出点合并为 42.49%。独立 Dhrystone 16 点、100 条窗口的三个种子均值为 38.06%。另做过长度和真实连续片段的抽样对照。 [消融和误差](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [长度](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) · [程序泛化](../20261128-wm-chiplet-p4-concorde-training-generalization/REPRODUCTION_AUDIT.md) | 未复现作者约 2% CPI 误差、ARM N1 和 TAO 同环境对照及原尺度泛化。 |
| 速度和完整成本 | 同机百万指令的预计算后查询为 312–325 微秒。两档从已有规范化轨迹开始的首次预测合计约 115.4 秒，gem5 完整命令中位值合计约 13.9 秒。 [速度和成本](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) | 原平台 168 微秒和超过 20 万倍的结果未复现。 |
| 分项消融、占用及归因 | 同 24 点只用解析下界的 MAPE 为 39.56%，结合分支为 10.36%，再加流水停顿为 8.79%，再加延迟分布为 6.43%。窗口、深度、训练量、占用及归因均有独立公开对照。 [分项消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [归因](../20261128-wm-chiplet-p4-concorde-branch-fix/derived/corrected_evaluation.json) | 原环境的归因量、Rename Queue 定义和占用预测精度仍待验收。 |
| 原版制品与来源 | 正式论文和机构存档已定位。项目复用 DynamoRIO 和 gem5 的开源制品。 [MIT 论文条目](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [源码核查](../20261127-wm-chiplet-p4-concorde/sources/SOURCES.md) · [存档请求](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) | 缺作者 Concorde 实现及许可证、权重、原标签与私有时序模拟器。 |

CPU DSE 的最终验收由同一轨迹的绝对周期、配置排序、瓶颈归因和完整成本共同决定。公开程序机制对照尚需补齐绝对计时。 [状态](phases/P4/phase_status.json) · [命令](commands.log)
