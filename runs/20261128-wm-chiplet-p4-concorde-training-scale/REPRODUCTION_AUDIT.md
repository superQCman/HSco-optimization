# ISCA 2025 Concorde 小规模复现验收

工作区已用公开 x86 负载与 gem5 执行功能、精度、泛化、速度和消融实验。本轮针对图 13 增加训练样本，并复做 300 与 1,521 轮的对照。原论文的数值和 CPU DSE 迁移精度仍待验收。 [ISCA 2025 论文](https://arxiv.org/html/2503.23076v1) · [本轮结果](phases/P4/PHASE_REPORT.md)

| 条目 | 当前可核对的公开证据 | 原版剩余缺口 |
| --- | --- | --- |
| §3–4 功能、TAGE 和预取 | Dhrystone、Huffbench、HPCG 已分别完成原生轨迹比对。已回放 TAGE 和步幅预取开关，14 项窗口资源分析与 3,873 列输入可追溯。本轮复核六种轨迹的顺序 TAGE 输入。 [功能证据](../20261128-wm-chiplet-p4-concorde-hpcg-onboarding/REPRODUCTION_AUDIT.md) · [生效配置](configs/GRID.json) | 作者的轨迹转换、静态指令分类、资源实现逐列等价及完整配置范围。 |
| 图 5–9 CPI、区域长度和抽样 | 已见程序换硬件的 24 个旧点为 6.43% 平均 CPI 误差，44 个合并留出点为 42.49%。本轮加入封存后测量的八个队列深度留出点。此前已测连续抽样、长短 ROI 和百万指令域。 [历史精度](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [长度](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) · [本轮分数](derived/training_size_summary.json) | 论文约 2% 的整体 CPI 误差、ARM N1、TAO 比较及十亿指令大样本。 |
| 图 10 和预处理成本 | 百万指令的固定特征查询约 312–325 微秒。已有规范轨迹时，两个硬件候选首次评估约 115.4 秒，同配置的 gem5 两次完整命令约 13.9 秒。 [分阶段计时](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) | 作者平台的同口径秒数及包括轨迹和预处理后的大规模摊销收益。 |
| 图 12–14 特征消融、数据量和泛化 | 已完成特征、窗口、层数的公开消融，以及 Dhrystone、Huffbench 与 HPCG 的少样本适配。本轮做固定的 72、96、120 标签比较，各比较两种训练轮数、三个种子。 [前轮消融和泛化](../20261128-wm-chiplet-p4-concorde-lq-coverage/REPRODUCTION_AUDIT.md) · [本轮曲线](derived/figure13_training_size.pdf) | 作者随机区域采样、训练集规模与原始测试曲线。 |
| §5.2.6、§6 占用和归因 | 已在公开 gem5 量到 ROB 和重命名链路占用，并复做小规模 Shapley 全组合。 [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [Shapley](../20261128-wm-chiplet-p4-concorde-shapley/phases/P4/PHASE_REPORT.md) | 作者重命名队列定义、归因比例和同平台数值。 |
| 作者制品 | 正式发表条目与论文可查，历史机构 ZIP 的访问记录为 HTTP 429。已有授权公开制品支持上述运行。 [制品核查](../20261128-wm-chiplet-p4-concorde-lq-coverage/environment/UPSTREAM_STATUS.md) | 可复跑的作者源码、权重、原始周期标签、可用许可及私有 gem5 派生时序环境。 |

局部矩阵和状态内核已经进入训练或前轮诊断。下一轮可使用论文表 2 的完整 CoreMark 作为新的留出程序。当前授权目录的 CoreMark 源码子集缺少完整入口与链表模块。上游完整构建明确包含这两个文件，下一轮可用官方源码单独冻结版本和预算。 [论文表 2](https://arxiv.org/html/2503.23076v1) · [EEMBC 官方构建](https://github.com/eembc/coremark/blob/main/Makefile)
