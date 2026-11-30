# ISCA 2025 Concorde 小规模复现验收

| 论文内容 | 已获得的公开复现证据 | 未完成 |
| --- | --- | --- |
| 功能、TAGE、开启步幅预取和各资源解析 | 已核对原生二进制、PC／REP、TAGE 计数、步幅预取开关及公式 1–6。两个留出长轨迹的 5,077 个解析窗口与分项归档一致。本轮增加两个真实训练轨迹的连续 TAGE 和八个长轨迹切片。 [预取与功能](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) · [公式与资源](../20261128-wm-chiplet-p4-concorde-resource-audit/phases/P4/PHASE_REPORT.md) · [本轮报告](phases/P4/PHASE_REPORT.md) | 作者原版制品的逐列等价、取指缓冲数量的 gem5 配置绑定。 |
| CPI 精度、泛化、长短轨迹、长程序抽样 | 已评估已见程序换硬件、输入和硬件双留出、程序族留出、长短和抽样。本轮用相同样本数比较冷暖追加和两种训练轮数，暖段双留出误差多数下降，冷段误差有退化。 [先前精度与泛化](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) · [抽样结果](../20261128-wm-chiplet-p4-concorde-sampling/REPRODUCTION_AUDIT.md) · [本轮冷暖评分](derived/phase_coverage_scores.json) | 原论文 2% 左右精度、ARM N1、TAO 与原大规模数据未复现。暖段只在两个熟悉程序的独立输入和一个留出硬件上评分。 |
| 查询速度、总成本、消融和归因 | 运行过固定特征查询、CPU 解析、gem5 端到端和逐项成本。已做特征、窗口、模型规模、训练量和资源归因对照。本轮记录两种训练轮数和暖态覆盖的代价。 [百万指令速度](../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [消融](../20261128-wm-chiplet-p4-concorde-corrected-ablations/phases/P4/PHASE_REPORT.md) · [分段资源诊断](../20261128-wm-chiplet-p4-concorde-resource-audit/phases/P4/PHASE_REPORT.md) | 原环境的速度量级、几何排序、归因与总成本仍待独立验收。上一轮 SQ 30 对照仍只有整段日志。 |
| 同版作者制品 | 原论文、原作者和存储库元数据可查，历史官方 ZIP 访问返回 429。本轮未下载文件。 [论文](https://arxiv.org/html/2503.23076v1) · [上游核查](environment/UPSTREAM_METADATA.md) | 作者源码和许可证、权重、模拟器派生代码、同版公开或授权数据未取得。 |
