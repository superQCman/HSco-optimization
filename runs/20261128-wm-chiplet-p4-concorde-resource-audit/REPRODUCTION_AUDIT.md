# ISCA 2025 Concorde 小规模复现验收

| 目标 | 已取得的公开证据 | 仍需验收 |
| --- | --- | --- |
| 论文功能、TAGE、开启步幅预取、逐资源解析 | 公开 x86 轨迹已用原生二进制、独立 gem5 PC 和 REP 行为核对。TAGE 和步幅预取关／开分支均有归档。本轮对两个长轨迹的 5,077 个窗口复算公式和分项。 [功能与预取](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) · [本轮公式和资源](derived/RESOURCE_AUDIT.json) | 作者原版、完整配置绑定和每分项特征精确等价性。取指缓冲数量在当前 gem5 适配器中固定为 1；作者实现的 CDF 特例仍无从比对。 |
| CPI 精度、泛化和抽样 | 已实际运行已见程序换硬件、程序与硬件双留出、长短模型、程序族留出与抽样。此次复算发现 Huffbench 暖态段高估主要出现在融合模型输出，按各窗最慢资源得到的解析值在该段接近 gem5。 [精度与泛化](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) · [图 9 结果](../20261128-wm-chiplet-p4-concorde-sampling/REPRODUCTION_AUDIT.md) · [本轮曲线](derived/huffbench_resource_audit.pdf) | 论文原 ARM N1、TAO 和跨平台精度未验证。两条公开轨迹的抽样预测仍未达到 5%。 |
| 速度、消融、资源归因 | 同输入的冷启动、温查询、归档资源表和 gem5 速度已实际对照。已有特征、长度、深度、训练量以及瓶颈占用等实验。本轮将整段平均值细化成 20 段真实资源占用，缓存、分支、加载时延和 SQ 证据可复算。 [速度及消融索引](../20261128-wm-chiplet-p4-concorde-length-accuracy/REPRODUCTION_AUDIT.md) · [本轮报告](phases/P4/PHASE_REPORT.md) | 作者报告的预处理、端到端成本和速度量级仍待同平台验收。两次扩大 SQ 虽正常结束，本轮仅取得日志汇总，无法认证分段与有效配置。 |
| 上游同版制品与可追溯性 | 论文公开。此前核查公开 MIT 归档时请求返回 429。当前证据包括命令、原始归档、预算与源码差异，未发起下载。 [论文](https://arxiv.org/html/2503.23076v1) · [作者制品核查](../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) · [校验清单](manifest.json) | 作者源码、权重、模拟器派生版本、同版数据或授权标签均未验收。 |
