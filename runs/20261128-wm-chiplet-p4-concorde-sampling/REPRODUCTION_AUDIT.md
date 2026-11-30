# ISCA 2025 Concorde 复现状态

| 论文实验 | 公开工作区小规模验收 | 作者论文结论 |
| --- | --- | --- |
| 功能、TAGE、步幅预取与逐资源解析 | 原生运行的轨迹用 gem5 提交 PC 核对。已有开启和关闭步幅预取对照，检查了 REP 路径、配置生效、分支计数及分析分量。本轮两条长轨迹的 20 个边界进一步对齐了连续 TAGE 与 O3 回放。 [功能与预取证据](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) · [区段证据](derived/o3_span_evidence.json) | 作者 DynamoRIO 数据处理与模拟器源代码等价性待验证。 |
| CPI 精度、泛化、长短轨迹 | 已对已见程序换硬件、程序和硬件双留出、不同长度训练集及六组程序完全留出实际评分。落差与随机种子敏感性都已保留。 [CPI、长度、留出证据](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) | 原论文 2% 左右精度和原 ARM N1／TAO 结果依赖原训练数据、标签及参考平台。 |
| 图 9 抽样 | 两条公开轨迹共 2,488 组选段计算。用段实测 CPI 时抽样增多改善整段估计。封存的三组预测在所有选段数下都没有达到 5% 的整段 CPI 误差门槛。Huffbench 暖态段出现已记录的输入取值变化。 [实验报告](phases/P4/PHASE_REPORT.md) · [图 9 对照曲线](derived/figure9_sample_counts.pdf) | 100 个样本的原 ARM N1 结论仍待独立验证。 |
| 速度、消融、归因 | 已做相同输入上预解析、温查询及 gem5 对照，实际运行了特征、窗口、模型规模以及训练量等消融和双因素、三因素瓶颈试验。各实验报告保留测量分母和正负结果。 [累积复现索引](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) | 论文所报的速度及归因结论仍需使用作者环境和测量分母验收。 |

论文公开可查。作者原版源码、构建制品、模型和同版标签仍未取得。此前访问 MIT 归档 ZIP 返回 429，附件内容尚未核验。本轮复用了已有输入和缓存，没有再次发起下载。 [论文](https://arxiv.org/html/2503.23076v1) · [归档核查](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json)
