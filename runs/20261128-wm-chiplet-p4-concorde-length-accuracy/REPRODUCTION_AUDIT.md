# Concorde 公开小规模复现 · 当前验收证据

本轮以 ISCA 2025 论文 Figure 7 为目标，用已验证的 CoreMark 矩阵和 Embench Huffbench 代码构造两组长度。两个长度各有独立训练头、同样大小的训练集和同一个配对留出设计。延用公开 gem5 的周期标签、修正后的顺序 TAGE 和当前分项公式。原始论文用 100k 与 1M 指令的各自数据重训。 [论文 Figure 7](https://arxiv.org/html/2503.23076v1#S5.SS1) · [冻结方案](configs/BUDGET_LOCK.json) · [本轮报告](phases/P4/PHASE_REPORT.md)

| 原目标的必要证据 | 实际验证位置 | 验收范围与缺口 |
| --- | --- | --- |
| 功能、TAGE、开启步幅预取与资源解析 | 公开二进制原生运行校验与完整 PC 对齐。资源界、指令依赖、访存、预取和分支各有配置与事件证据。本轮归档 Huffbench 的预取关／开两档中，分项表的完整结果与原逐点解析相等。 [主要运行](../20261127-wm-chiplet-p4-concorde-paper-repro/phases/P4/PHASE_REPORT.md) · [TAGE 修正验证](../20261128-wm-chiplet-p4-concorde-branch-fix/phases/P4/PHASE_REPORT.md) · [本轮预取与重复写复算](derived/archival_rep_parity.json) | 公开 x86 路径已测试。作者 DynamoRIO 处理、完整私有缓存规则与源代码等价性仍待核验。 |
| CPI 精度、已见与未见条件 | 原 56 点组合头在已见程序换硬件的 24 点上为 6.43% MAPE，严格 44 点留出为 42.49%。六个工作负载组均已轮流完全留出，并测试了 0／1／3 点适配。本轮两长度各 12 训练点与 8 个双留出参考。 [原留出和消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/derived/paired_ablations.json) · [程序留出](../20261128-wm-chiplet-p4-concorde-training-generalization/phases/P4/PHASE_REPORT.md) · [长短配对](derived/figure7_results.json) | 多个公开样本下有实际正负结果。原论文随机 100k 的 2.03%、原 1M 模型的 1.75%、原 ARM N1／TAO 数字依赖不同数据及参考平台。 |
| 单核速度、预处理和完整成本 | 两个匹配硬件设计的百万指令查询为 312–325 微秒，约为 gem5 区域仿真的 1.93–1.95 万倍。两档首次从规范化轨迹到预测合计约 115.4 秒，gem5 完整命令共约 13.9 秒。另有 64 点共用表与逐点解析特征严格相同。 [百万指令速度](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [64 点预处理](../20261128-wm-chiplet-p4-concorde-precompute/phases/P4/PHASE_REPORT.md) | 具备模拟器参考与各成本阶段的实际计时。论文平台的 168 微秒和平均超过 20 万倍未复现。 |
| 消融与扩展实验 | 特征组成、窗口、模型规模、误差尾部、训练量和工作负载适配均已实际运行。占用试验在公开 gem5 对 104 个相同配置采样。 [修正消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) | 公开 ROB 占用误差不达原论文，原 Rename Queue 定义待核验，种子和程序会影响当前消融。 |
| 归因和长程序抽样 | 已运行双因素和三因素配置全组合，也有连续约 28k CoreMark 区段的公开抽样。 [归因](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) · [修正归因](../20261128-wm-chiplet-p4-concorde-branch-fix/derived/corrected_evaluation.json) · [现有抽样](../20261127-wm-chiplet-p4-concorde-paper-repro/derived/long_region_comparison.json) | HPCG 的 ROB 贡献量有明显误差；原 Search3、MSHR、1B 轨迹以及论文大规模综合结论尚缺。 |
| 命令、预算与可复算证据 | 该轮先冻结输入、配置及分割。八条真实执行的轨迹和注册文件、四十个 O3 标签的计数与原始统计、预测封存、配对表、CDF、预算在同一运行目录。 [命令](commands.log) · [预算与阶段](phases/P4/phase_status.json) · [前轮总表](../20261128-wm-chiplet-p4-concorde-training-generalization/REPRODUCTION_AUDIT.md) | 可从授权目录重算本地小规模结果。无作者原始环境可验证其绝对数字。 |

## 同版制品

ISCA 正式论文和公开预印本已经定位。此前查验的源码、源码许可证、权重、作者 gem5 派生模拟器、SPEC／私有数据仍未取得。MIT 自动存档 ZIP 那次公开访问返回 429，成员未知。本轮补看 TAO 原论文和作者实验室论文条目。所见链接提供论文、DOI、视频，以及引用的另一项 SimNet 工作，未找到可以和 Concorde 原平台配对的 TAO 源码与 N1 标签。 [Concorde 来源核查](../20261127-wm-chiplet-p4-concorde/sources/SOURCES.md) · [ZIP 访问记录](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) · [TAO 原论文](https://arxiv.org/html/2404.10921v2) · [作者实验室出版物](https://max-systems-lab.github.io/publications/)

作者原版精度、速度及归因仍未完成验收。公开侧下一个有独立信息的最小对照是沿用真实连续长 ROI，按预定规则取多个不重叠短段，用同一配置的整段 gem5 周期检验抽样收益。最终还需共同验收 CPU DSE 的周期精度、候选排序、瓶颈归因与总成本。
