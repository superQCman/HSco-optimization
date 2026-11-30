# P4 · Concorde 步幅预取正对照

## 做了什么

在已有定点浮点流 `fp_stream` 上补齐同一 ELF 的验证链。用作者论文所用的 DynamoRIO 采集方法，采集并逐条核对该程序的 9,210 条测量区指令、1,535 次读、1,535 次写和 1,535 条条件分支方向。计算数据的绝对地址一致，唯一的预热访存在不同栈位置。该旧程序以正常退出作为原生功能检查，未输出数值校验和。复用已修正的公开 gem5 AtomicSimpleCPU TAGE 参考，区间内为 2/1,536 次误判，包含仿真区间统计边界。 [论文 §3.1](https://arxiv.org/html/2503.23076v1#S3.SS1) · [原始轨迹](../../raw/P4/stream_dynamorio_capture.tar.gz) · [核对数据](../../derived/stream_comparison.json)

## 为什么做这组对照

Huffbench 区间的 O3 预取发出数为 0，浮点流有实际发出的请求。对每个预取设置，QEMU 与官方 DynamoRIO 得到的全部 3,873 列输入和 14 组资源开销完全相同。仅改变步幅预取开关，解析的 ROB 与 Load Queue 各有 23 个指令窗口发生变化。开启档给出 356 个候选与 92 次预取命中，gem5 O3 的原始统计为 356 个候选、356 个请求发出、92 个用到。这里的解析缓存插入次数为 92，和模拟器的请求次数口径不同。 [逐窗口资源原表](../../derived/resources.json.gz) · [同一 ELF 的初次机制对照](../../../20261127-wm-chiplet-p4-concorde-paper-repro/derived/round_1_mechanisms.json)

| 同一浮点流的预取设置 | 解析 CPI 下界 | gem5 O3 L1D 需求缺失 | gem5 O3 周期 |
| --- | ---: | ---: | ---: |
| 关闭 | 1.35624 | 1,192 | 25,641 |
| 度数 4 | 1.35244 | 139 | 25,997 |

解析 CPI 下界下降 0.28%，O3 总周期增加 1.39%。实测的公开模拟器参考表明，单资源局部改善不足以确定整核周期的变化方向。此组只验证轨迹、分项资源和预取计数，未训练或测试新融合模型。 [复算](../../derived/verified.json) · [原始 O3 开启统计](../../../20261127-wm-chiplet-p4-concorde-paper-repro/raw/P4/o3_tage_prefetch_stream/stats.txt) · [原始 O3 关闭统计](../../../20261127-wm-chiplet-p4-concorde-paper-repro/raw/P4/o3_tage_stream/stats.txt)

## 预算和后续

一次原生检查、一次官方采集和解码、四次解析。复用两个 O3 和一个 TAGE 回放结果，未新增模拟器运行、下载或训练。五个原始二进制归档成员重新校验后清理本轮临时目录。Git 元数据不可用。 [冻结预算](../../configs/BUDGET_LOCK.json) · [实际命令](../../commands.log) · [预算实耗](../../derived/BUDGET_USED.json) · [文件清单](../../manifest.json)

P4 保持部分复现。公开模型接下来需要通过同一轨迹在 O3 下的绝对 CPI、排序和机制方向验证。作者同版复现依赖原始制品及参考样本。 [整体验收](../../REPRODUCTION_AUDIT.md)
