# ISCA 2025 Concorde 小规模复现验收

复用论文的逐资源解析、轨迹统计和轻量组合思路，在公开 x86 轨迹与 gem5 周期参考上逐项对照。目标包括 CPI 精度、未见硬件和程序的泛化、完整成本、配置排序和瓶颈归因。整体验收为部分复现。 [论文 §3–6](https://arxiv.org/html/2503.23076v1#S3)

| 论文范围 | 已运行的公开证据 | 剩余差距 |
| --- | --- | --- |
| §3.1 官方采集与动态访存 | 正式 DynamoRIO 11.2.0 从归档重放 Dhrystone，压缩流解码后的二进制逐字节一致。Huffbench 新采集逐条验证 33,283 次访存和六条 REP 指令的 1,568 次写。 [本轮报告](phases/P4/PHASE_REPORT.md) | 作者当时的 DynamoRIO 版本、轨迹处理代码和完整指令覆盖等价性待核对。 |
| §3–4 TAGE、步幅预取和解析资源 | Huffbench 两种轨迹在同档的 14 项资源表及 3,873 列特征一致。修正后的顺序 TAGE 可复算。Huffbench 启用档的解析插入为 3，O3 发出为 0。独立浮点流已有 356 次 O3 发出和 92 次被使用。 [特征与计数](derived/huff_analysis_comparison.json) · [浮点流正对照](../20261127-wm-chiplet-p4-concorde-paper-repro/derived/round_1_mechanisms.json) | Huffbench 请求机制尚未与 O3 对齐，作者 Simple 分支计时、取指缓冲和部分缓存机制仍待验收。 |
| §5.1 CPI 精度、长度和抽样 | 修正后的已见程序换新硬件 24 点 MAPE 为 6.43%，严格留出 44 点为 42.49%。独立长短配对及连续程序抽样已做。 [修正消融和留出](../20261128-wm-chiplet-p4-concorde-corrected-ablations/derived/paired_ablations.json) · [长度](../20261128-wm-chiplet-p4-concorde-length-accuracy/derived/figure7_results.json) · [抽样](../20261128-wm-chiplet-p4-concorde-dhr-transfer/phases/P4/PHASE_REPORT.md) | 未复现论文约 2% 误差、ARM N1／TAO 的同平台数字、1B 指令的原实验。 |
| §5.1–5.2 单核速度、预处理与消融 | 百万指令的两档预计算后查询为 312–325 微秒，较同机 gem5 测量区约 1.93–1.95 万倍。两档首次从规范化轨迹到预测合计约 115.4 秒，gem5 完整命令合计约 13.9 秒。资源、特征、窗口、深度和样本量消融已运行。 [速度与成本](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) | 作者平台约 168 微秒与平均超过 20 万倍的同口径结果未复现。 |
| §5.2.5 完全未见程序及少样本适配 | 完全留出多个程序组，已做 0、1、3 点适配和等样本数量的覆盖对照。 [留出与适配](../20261128-wm-chiplet-p4-concorde-training-generalization/phases/P4/PHASE_REPORT.md) · [配置排序](../20261128-wm-chiplet-p4-concorde-dhr-matched-rob/phases/P4/PHASE_REPORT.md) | 稳定的跨程序泛化和作者大数据适配曲线仍待验收。 |
| §5.2.6 与 §6 占用和归因 | 公开 gem5 ROB 和重命名相关占用已采样，多个小规模 Shapley 因素组合已回放。 [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [修正归因](../20261128-wm-chiplet-p4-concorde-branch-fix/derived/corrected_evaluation.json) | 作者 Rename Queue 定义与 Search3、MSHR 原结果缺失。公开 HPCG 对照仍有明显 ROB 归因误差。 |
| 作者同版制品 | 正式论文和 MIT 论文条目已确认，公开自动存档此前返回 429。 [MIT 论文条目](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [存档核查](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) | 未取得作者 Concorde 源码与许可证、原始标签和权重、私有 gem5 派生时序模拟器。 |

本轮仅追加公开功能链的核验和已归档 O3 标签复算。CPI 精度、速度和消融评价继续引用各自的独立实验。 [本轮状态](phases/P4/phase_status.json) · [本轮命令](commands.log)
