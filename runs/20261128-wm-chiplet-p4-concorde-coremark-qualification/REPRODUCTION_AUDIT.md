# ISCA 2025 Concorde 复现验收

当前工作区按论文公开的方法复做工作负载轨迹、逐资源性能界、融合 CPI、泛化、消融、速度和归因。加上本轮完整 CoreMark，已保留能复算的公开 x86 小规模对照。论文原版及其数值结论保持部分复现。 [论文](https://arxiv.org/html/2503.23076v1) · [最新完整 CoreMark 报告](phases/P4/PHASE_REPORT.md)

| 论文中的实验 | 已取得的证据 | 尚待验证 |
|---|---|---|
| §3–4 轨迹、解析及融合 | 原生 DynamoRIO、独立 QEMU 和完整 CoreMark O3 提交序列对齐。TAGE、度数 4 的步幅预取、14 项窗口资源开销与 3,873 列输入均有可追溯记录。浮点流正对照观察到预取请求实际发出。 [完整轨迹](derived/complete_trace_proof.json) · [资源](derived/analytical_resource_proof.json) · [预取正对照](../20261128-wm-chiplet-p4-concorde-dynamorio-stride/phases/P4/PHASE_REPORT.md) | 作者同版轨迹分类、逐列等价与同架构特征。 |
| 图 5–9 CPI、区域长度及抽样 | 本轮六档新 O3 对照和独立评分完成，完整 CoreMark 的融合平均误差 38.33–43.43%。既有公开测试覆盖不同区域长度、连续抽样和百万指令。 [六档 CPI](derived/coremark_holdout_summary.json) · [长度和抽样](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) | 作者随机采样分布的 2.03%、原始 ARM N1／TAO，以及十亿指令级对照。 |
| 图 10 与预处理成本 | 已有资源表的百万指令查询在单核上约 312–325 微秒。已有规范轨迹时，两档首次评估约 115.4 秒，同配置的两次完整 gem5 命令约 13.9 秒。 [阶段计时](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) | 作者平台的单次时延和大规模候选下的总成本优势。 |
| 图 12–14 特征与训练消融、跨负载泛化 | 已见程序换硬件的 24 个点上，资源汇总的平均 CPI 误差 39.56%，完整融合 6.43%。已运行窗口长度、网络层数、标签规模、跨程序留出和 HPCG 少样本适配。完整 CoreMark 的结果显示更多标签改善周期排序的同时，绝对 CPI 误差可能上升。 [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [训练量](../20261128-wm-chiplet-p4-concorde-training-scale/REPRODUCTION_AUDIT.md) · [HPCG](../20261128-wm-chiplet-p4-concorde-hpcg-onboarding/REPRODUCTION_AUDIT.md) | 作者原始训练规模、划分、适配曲线以及新程序上的稳定精度。 |
| §5.2.6、§6 占用和归因 | 已用公开 gem5 核对 ROB 和重命名阶段占用，并做小规模完整 Shapley 组合。 [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [归因](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) | 作者重命名队列定义、归因比例及平台。 |
| 作者制品、原始数据与许可 | 已核对论文正式条目和 MIT 存档记录。机构 ZIP 访问历史为 HTTP 429。当前运行复用已获授权的公开工具及发布的基准程序。 [制品记录](../20261128-wm-chiplet-p4-concorde-lq-coverage/environment/UPSTREAM_STATUS.md) | 可运行的作者源码及许可、权重、周期标签和私有 gem5 派生环境。 |

完整 CoreMark 本轮记录了只改 Load Queue 的两组周期差，以及只改预取或 ROB 的配对。每项维护配置、事件与开销可复算的证据链。CPU DSE 的筛选仍需独立通过绝对 CPI 和候选硬件周期差两项验收。 [配对汇总](derived/coremark_holdout_summary.json) · [逐窗记录](derived/coremark_window_pair_residuals.json.gz)
