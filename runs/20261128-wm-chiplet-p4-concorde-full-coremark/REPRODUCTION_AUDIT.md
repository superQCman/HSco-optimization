# ISCA 2025 Concorde 复现验收更新

本轮把实验从 CoreMark 矩阵或状态片段推进到上游完整 CoreMark 的功能执行。完整 TAGE／ROI 计数已经取得，原生轨迹末尾及独立 O3 精度对照仍待验收。 [本轮结果](phases/P4/PHASE_REPORT.md) · [论文](https://arxiv.org/html/2503.23076v1)

| 目标 | 可复算证据 | 剩余缺口 |
| --- | --- | --- |
| 真实轨迹与组件解析 | 已对 Dhrystone、Huffbench、HPCG 完成公开轨迹核对，到本轮已获得完整 CoreMark 的顺序回放和原生轨迹前缀。TAGE、步幅开关和 14 项资源的老实验可以复算。 [前轮证据](../20261128-wm-chiplet-p4-concorde-hpcg-onboarding/REPRODUCTION_AUDIT.md) · [完整 CoreMark 顺序证据](derived/atomic_full_mark.json) | 完整 CoreMark 动态访存尾部、原作者实现和完整参数空间。 |
| CPI 精度、泛化 | 已做公开程序、硬件留出和连续采样。本轮完整程序的预测与六档周期仍待测试。前轮矩阵内核在四个微小周期差的点达到低误差，流式访存与 HPCG 的明显队列差仍存在。 [前轮数值](../20261128-wm-chiplet-p4-concorde-training-scale/phases/P4/PHASE_REPORT.md) | 完整 CoreMark 留出、原论文约 2% CPI、ARM N1 和 TAO 的同版对照。 |
| 速度、消融 | 已做解析、共享表、热查询与 gem5 拆分计时。已做特征、训练量和训练轮数等消融。 [速度](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [训练量](../20261128-wm-chiplet-p4-concorde-training-scale/REPRODUCTION_AUDIT.md) | 原作者平台速度和精度并行验收，端到端成本摊销。 |
| 作者制品 | ISCA 正式文章和 MIT 书目可查。机构 ZIP 的历史访问返回 429。当前复用了已授权的公开源码快照。 [制品核查](../20261128-wm-chiplet-p4-concorde-lq-coverage/environment/UPSTREAM_STATUS.md) | 原实现、可用许可证、权重、原始数据和私有 gem5 派生时序后端。 |

本轮阶段状态为 `partial`。 [机器状态](phases/P4/phase_status.json) · [清单](manifest.json)
