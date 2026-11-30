# ISCA 2025 Concorde 小规模复现验收

公共方法的轨迹、解析和评估可以复算。论文同版结论与跨程序稳定精度的验收仍未完成。 [正式论文](https://arxiv.org/html/2503.23076v1)

| 目标 | 已获得的可核对证据 | 剩余缺口 |
| --- | --- | --- |
| §3–4 轨迹、解析与 TAGE | Dhrystone 原始归档重新解码逐字节一致，Huffbench 192 字节的官方与完整 QEMU 逐条对齐。两版公开 gem5 的分支行为差异有回放记录。14 组资源和 3,873 列融合输入可追溯。 [Dhrystone](../20261128-wm-chiplet-p4-concorde-dynamorio-huff/derived/dhr_archive_replay.json) · [本轮全量对齐](derived/tail_full_archive_parity.json) | 作者的轨迹处理、缓存模型、解析源码及其完整参数覆盖。 |
| §3–4 步幅预取与资源计时 | 浮点流的预取、写请求响应及整核周期有可复算证据，HPCG 预取收益的方向通过配对验证。 [存储尾部与评分](../20261128-wm-chiplet-p4-concorde-prefetch-timing/phases/P4/PHASE_REPORT.md) | 当前模型在写队列及资源之间的相互影响上还有误差。 |
| §5.1 CPI 精度、速度、成本和取样 | 曾在 24 个已见程序换硬件点得到 6.43% MAPE，44 个不同留出点合并为 42.49%。百万指令预计算后查询需 312–325 微秒，两档从已规范化轨迹开始首次预测约 115.4 秒，gem5 完整命令约 13.9 秒。已有配对区域长度和连续抽样。 [误差和消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [成本](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [长度与抽样](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) | 论文约 2% 的整体误差、ARM N1 与 TAO 的同环境对照、十亿指令规模及论文平台速度。 |
| §5.2.5 未见程序与 Figure 14 | Huffbench 三份同程序输入中用一份适配、两份留出。固定 0、1、3、8 标签和三种子，8 档复跑与历史 O3 周期和统计逐项一致。三标签时两份留出分别为 7.26% 与 34.90% MAPE。 [本轮报告](phases/P4/PHASE_REPORT.md) · [复现图](derived/figure14_public_huffbench.pdf) | 192 字节输入的绝对精度，以及跨程序家族与论文规模的适配曲线。 |
| §5.2 与 §6 消融、占用和 Shapley | 已实际比较特征、窗口、层数、训练集样本量和公开 O3 占用，并回放若干因素全组合。 [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [占用](../20261128-wm-chiplet-p4-concorde-occupancy/phases/P4/PHASE_REPORT.md) · [归因](../20261128-wm-chiplet-p4-concorde-branch-fix/derived/corrected_evaluation.json) | 原环境的重命名队列口径、完整因果归因和硬件排序。 |
| 同版作者制品 | 论文与公开机构元数据已有记录。此前访问机构所列 ZIP 返回 429。 [MIT 论文条目](https://dspace.mit.edu/entities/publication/57d54507-bbb8-4968-9e38-d6422ca39dac) · [存档核查](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) | 合法可运行的作者实现及其许可、权重、训练和测试样本、私有 gem5 派生时序模拟器。 |

最终用作 CPU DSE 时，绝对周期、候选排序、瓶颈归因和完整成本需要分别验证。 [机器可读阶段状态](phases/P4/phase_status.json)
