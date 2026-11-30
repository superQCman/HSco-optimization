# 项目实验图谱与主线回归

本轮整理冻结时已归档的 60 次运行、66 份阶段状态和三个主线负载的早期 H100 证据。可交互查阅每轮原始结果和验收状态。结果文件中的有效数值可选指标、查看逐点数据和导出 CSV。原始轨迹、超大文件和中间产物可通过链接回查。 [实验图谱](../../index.html) · [来源目录](../../derived/SOURCE_INDEX.csv) · [验收状态目录](../../derived/GATE_INDEX.csv)

- 项目总览绘制 9 页，覆盖真实动态分支、A/B 芯粒展开、CPU 三方计时、NPU 对齐、另两个工作负载和主线依赖。 [项目总览图](../../wm-chiplet-results.pdf)
- Concorde 专册共 23 页。四页新图汇总冻结盲测、真实 LayerNorm、机制对照和开销。十九页原图保留历次已归档的论文对应复现和诊断。页码、原路径和文件指纹可查。 [Concorde 复现与验证图册](../../concorde-validation.pdf) · [原图索引](../../derived/CONCORDE_FIGURE_INDEX.csv)
- 图谱保留有效的反例、对照和失败验收，单列缺失及被拒绝的数值。多个阶段引用同一数据时保留上下文。避免用跨轮重复样本计算合并误差。 [索引统计](../../derived/RUN_INDEX.json) · [图表数据与来源](../../derived/OVERVIEW_METRICS.csv)
- 核验冻结清单、来源完整性、数据表结构、PDF 页数、PNG 文件和离线交互逻辑。通过范围为本轮证据归档和可视化。 [交付核验](../../derived/VALIDATION.json) · [阶段状态](./phase_status.json)

主线以 TD-MPC2＋AdaReP 的 480／640 KiB 两档为先。真实 LayerNorm 单点的 Concorde 对 gem5 误差为 7.42%。P4 尽快核对 CPU 写队列服务及实机计时边界，并对真实 NPU 尾块和相邻 DMA 做成可配对的周期参考。完成局部验证后复跑两档排序，逐步接入独立整窗和回合质量参考。WorldParticle 和 Cosmos＋WorldCache 可并行打通轨迹入口。端到端时延、候选选型和搜索成本的结论按 P6–P8 验证。 [主线后续任务](../../MAINLINE_NEXT_CN.md)

所有本轮程序均处理归档数据，新增基准、详细仿真、RTL、综合以及权重下载次数为零。编排命令、终止状态、输出与资源记录随目录保存。 [命令记录](../../commands.log) · [成本明细](../../cost_ledger.csv) · [预算用量](../../derived/BUDGET_USED.json)

