# Concorde 论文复现证据与差距

对象是 ISCA 2025 Concorde。当前能核验的结果来自按论文方法重建的公开 x86 实现和 gem5 v24.1.0.2。MIT 机构库提供正式论文，论文说明计时参考为私有 gem5 派生模拟器。此前的作者制品检索和本轮公开来源复核尚未获得可运行的原版 Concorde 源码、对应源码许可、固定权重、同版 DynamoRIO 区段和 ARM N1／TAO 标签。以下结论各自保留实际范围。 [论文及 DOI](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [作者制品核查](../20261127-wm-chiplet-p4-concorde/sources/SOURCES.md) · [论文方法](https://arxiv.org/html/2503.23076v1)

| 论文范围 | 已验证的公开工作 | 结论边界 |
| --- | --- | --- |
| §3–4 轨迹与资源模型 | QEMU 功能轨迹、指令语义和依赖、缓存顺序回放、ROB 和队列排程、窗口 IPC 界、分支特征及预取机制有运行证据。式 6 窗口分布在 Dhrystone 核对了 176 个资源块。 [方法文本](../20261127-wm-chiplet-p4-concorde-paper-repro/sources/PUBLIC_PROTOCOL.md) · [式 6 审计](../20261128-wm-chiplet-p4-concorde-dhrystone/derived/eq6_audit.json) | 公开 x86 操作和配置有明确适用域。旧顺序核的 TAGE 更新时机需要修正回放，不能把顺序误判数字当成已验证的正确输入。 [分支证据](derived/serial_branch_input_audit.json) |
| §5.1 跨硬件 CPI 与固定架构 | 已见程序配 24 个新硬件点，原 400 条和主种子为 5.91% MAPE。固定均衡 x86 10 点为 18.63%。两档区域长度及同一完整 CoreMark 区段的抽样也已量化。 [公共主实验](../20261127-wm-chiplet-p4-concorde-paper-repro/phases/P4/PHASE_REPORT.md) | 论文在其随机区段和架构上给出 2.03% MAPE，N1 上为 3.5%，同平台 TAO 为 7.8%。同版数据未取得，当前准确率对应原特征版本，TAGE 更新修正后须回验。 [原实验](https://arxiv.org/html/2503.23076v1#S5.SS1) |
| §5.1 速度 | 已预计算特征时，三个样例的融合查询相对各自 gem5 ROI 快 261–1,328 倍。计入逐点冷解析，三个样例均慢于 gem5 ROI。 [速度记录](../20261127-wm-chiplet-p4-concorde-paper-repro/derived/paper_experiment_summary.json) | 论文在 100 万条指令区域报告超过 10 万倍的已预计算查询加速。当前窗口、代码与仿真环境不同，作者的大规模 TPU 实验待证。 [原实验](https://arxiv.org/html/2503.23076v1#S5.SS1) |
| §5.2.1 误差尾部 | 44 个留出点获得 130 万条对齐指令的实际计时。全指令跨度和最长微操作口径的高延迟比分布明显不同。 [Figure 11 对照](../20261128-wm-chiplet-p4-concorde-figure11/phases/P4/PHASE_REPORT.md) | 未达到论文的原始平台分布和趋势。 |
| §5.2.2 特征、窗口和网络规模消融 | 24 点特征逐层加入后的 MAPE 为 39.56%、11.77%、10.18%、5.91%。100／200／400 条窗口及三种 MLP 规模均按同划分和三个种子实际执行。 [特征消融](../20261127-wm-chiplet-p4-concorde-paper-repro/phases/P4/PHASE_REPORT.md) · [窗口](../20261128-wm-chiplet-p4-concorde-window-ablation/phases/P4/PHASE_REPORT.md) · [模型规模](../20261128-wm-chiplet-p4-concorde-depth-ablation/phases/P4/PHASE_REPORT.md) | 程序与硬件同时未见时，窗口影响大，增加容量也可能降低泛化。须复测分支输入修正后的比较。 |
| §5.2.3 预计算 | 64 个完全相同的角点，完整提取从 144.01 秒降至首建、保存、读取、查询合计 18.53 秒。全部特征和 CPI 逐点相等。量化网格也已实测。 [预处理复现](../20261128-wm-chiplet-p4-concorde-precompute/phases/P4/PHASE_REPORT.md) | 论文的 100 万条区域全网格和量化网格预处理分别为 3,959 与 257 秒。本地使用已规范化轨迹和既有分支输入。 [原实验](https://arxiv.org/html/2503.23076v1#S5.SS2.SSS3) |
| §5.2.4–5 训练量及未见程序 | 14／28／56 个训练样本的 24 点误差依次为 8.52%、8.40%、5.91%。已有 CoreMark 内核留出、少量锚点适配、HPCG、Huffman 和 Dhrystone 的独立对照。 [主实验](../20261127-wm-chiplet-p4-concorde-paper-repro/phases/P4/PHASE_REPORT.md) · [独立 Dhrystone](../20261128-wm-chiplet-p4-concorde-dhrystone/phases/P4/PHASE_REPORT.md) | 不同程序与不同档位的平均误差和排序结论各自有效，普遍跨程序精度尚未验证。 |
| §5.2.6 其他结构指标 | 本轮没有拟合平均 Rename Queue 和 ROB 占用。公开 O3 资料须单独审计其统计口径。 | 论文该扩展数值未复现。 |
| §6 资源归因 | 两资源的已有结果与本轮三个三资源全组合均可按式 8 复算。共 24 个配对角点和 36 条有效配置边，HPCG 发现融合模型低估 ROB。 [本轮报告](phases/P4/PHASE_REPORT.md) | MSHR 在当前实现之外，作者的 Search3、N1 和大规模归因结论仍缺同版证据。 |

接下来优先隔离复现上游 SimpleCPU 分支提交更新修正，随后用已经封存的划分和 gem5 周期估计对主要 CPI 和归因结论的影响。上游修复对应执行路径，项目约束仍是可追溯解析和独立仿真参考。结果未达到直接作为 CPU＋NPU 目标系统时延的验收条件。 [上游 v25.1.0.0](https://github.com/gem5/gem5/blob/v25.1.0.0/src/cpu/simple/base.cc) · [本轮状态](phases/P4/phase_status.json)
