# ISCA 2025 Concorde 逐项复现审计

当前有效版本为基于论文的公开 x86 实现。功能路径来自已校验的轨迹、公开 gem5 的顺序和周期级参考及分项解析；学习头只组合明确的解析特征。此处以论文公开预印本分节和已封存的实际运行结果为准，保留原样复现缺口。 [正式论文条目](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [公开论文](https://arxiv.org/html/2503.23076v1)

| 目标 | 已核验的运行证据 | 缺失或未复现的结论 |
| --- | --- | --- |
| §3–4 真实轨迹与可追溯解析 | QEMU 和原生校验结果一致。追踪寄存器、实际访存、依赖和动态分支。公开实现已有缓存顺序回放、L1D 步幅、ROB、Load/Store Queue、I-cache 和发射带宽等分项。缓存预取开关、TAGE 路径、原论文窗口吞吐式和权重输入均有原始对照。修正前后顺序分支测得 28 组。 [方法和实际机制](../20261127-wm-chiplet-p4-concorde-paper-repro/phases/P4/PHASE_REPORT.md) · [式 6 审计](../20261128-wm-chiplet-p4-concorde-ipc-audit/derived/eq6_audit.json) · [TAGE 修正](../20261128-wm-chiplet-p4-concorde-branch-fix/phases/P4/PHASE_REPORT.md) | 作者 DynamoRIO 输入、完整缓存规则、同版实现，公开代码中的原版等价性。用于归因的 MSHR 扩展仍未支持。 |
| §5.1 CPI 与硬件泛化 | 修正后的 56 点模型在 24 个已见程序换硬件点达到 6.43% MAPE，8/8 选中最快，44 个严格留出点为 42.49%。有固定均衡架构和连续 CoreMark 抽样对照。 [修正后的主结果](../20261128-wm-chiplet-p4-concorde-corrected-ablations/derived/paired_ablations.json) · [抽样](../20261127-wm-chiplet-p4-concorde-paper-repro/derived/long_region_comparison.json) | 论文随机 100k 区段的 2.03%、百万区段单独训练的 1.75%、ARM N1 的 100k 区段 3.25% 及同版 TAO 对照都缺同口径复现。论文 3.5% 是 1B 长程序采样估计的结果。 [论文 §5.1](https://arxiv.org/html/2503.23076v1#S5.SS1) |
| §5.1 Figure 10 与 §5.2.3 速度 | 同一公开程序 111,466 和 1,000,189 条指令，两档 ROB 均已实测。百万档查询 312–325 微秒，gem5 ROI 6.09–6.28 秒，速度比 19,305–19,490 倍。从已有规范轨迹首次两档评估为 115.41 秒，gem5 完整命令之和 13.88 秒。另有 64 点严格匹配的解析共用表实验，约 7.77 倍。 [百万指令实测](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [64 点共表](../20261128-wm-chiplet-p4-concorde-precompute/phases/P4/PHASE_REPORT.md) | 原论文的 168 微秒、百万区段平均超 20 万倍和 1B 平台绝对速度未复现。两档首次成本未回收。公共百万指令点沿用原 56 点模型，未训练同版长区域模型。 |
| §5.2.1 Figure 11 | 使用原 44 个逐指令对齐参考复做误差尾部。修正特征后超过 10% CPI 误差的点从 23 到 25；整条指令与最长微操作两种时序口径的高比值点为 37 与 9。 [逐条与误差](../20261128-wm-chiplet-p4-concorde-corrected-ablations/derived/figure11_corrected.csv) | 论文 ARM/私有模拟器的误差尾部分布和原始时序解释未复现。 |
| §5.2.2 Figure 12 等消融 | 纯解析资源界、分支融合、加入流水线、加入延迟特征依次为 39.56%、10.36%、8.79%、6.43%。三种窗口、三种容量各自保留三种种子结果。 [配对表](../20261128-wm-chiplet-p4-concorde-corrected-ablations/derived/paired_ablations.json) | 未见程序上窗口和模型规模影响显著，无法把原论文的窗口趋势推广到当前程序。 |
| §5.2.4–5 Figure 13、14 | 14／28／56 点在共同 24 点为 8.18%／6.11%／6.43%。六组逐一完全留出。30 个新硬件点加入 0／1／3 点为 541.17%／40.68%／12.23%，全部训练池为 6.58%。独立 Dhrystone、HPCG、Huffman 另留有原始证据。 [训练与程序留出](phases/P4/PHASE_REPORT.md) · [外部程序](../20261128-wm-chiplet-p4-concorde-dhrystone/phases/P4/PHASE_REPORT.md) | 作者的大样本训练曲线与全程序泛化误差量级未复现。少样本预测改进与排序需分别评估。 |
| §5.2.6 ROB 与 Rename Queue | 104 个相同配置采样 7,007,044 周期。公开 ROB 在 44 个留出点误差 50.16%，重命名至 IEW 链路 61.71%。 [占用复算](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) | 论文的 Rename Queue 定义和 2.23%／2.50% 参考精度未复现。 |
| §6 归因 | 两资源及三个三资源全组合均有实际模拟标签。HPCG 的修正融合模型给 ROB 的贡献为 +0.0239 CPI，gem5 为 +3.5192 CPI。 [归因配置和原始结果](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) · [修正归因](../20261128-wm-chiplet-p4-concorde-branch-fix/derived/corrected_evaluation.json) | Search3、N1 上的原版排序、MSHR 归因及大规模评估仍缺。 |

**验收状态为部分复现。** 公开小规模实现已实际执行并覆盖上述主要协议的正负结果。论文原版源码、许可证、权重、周期模拟器、动态区段与原标签尚无充分证据。MIT 条目访问自动存档 ZIP 返回 429，ZIP 成员未读取。作者同版复现的最小实验依赖可获取的作者制品和参考数据，尤其是相同程序、相同配置的 CPI、速度和归因。 [来源查验](../20261127-wm-chiplet-p4-concorde/sources/SOURCES.md) · [ZIP 状态](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json)

CPU Chiplet DSE 最终需要比较候选周期、排序及归因，并核对包含预处理和查表的总成本。当前的公开结果仍给出需要用同配置 gem5 单独核对的误差和排序边界。 [本轮阶段与预算](phases/P4/phase_status.json)
