# P4 · Concorde 官方轨迹重放与 Huffbench 对照

## 做了什么

复用 DynamoRIO 11.2.0 的压缩工具包和定点程序。先在新目录用 Dhrystone 归档重新生成转换后的轨迹，解压后逐字节相同。全程取指 111,659 条，其中区域前和区域内共 111,648 条记录与旧证据逐条相同。随后原生运行并正式采集公开 Embench-IoT 1.0 的 Huffbench，同一 ELF 原生与采集时均输出校验值 `2a4a6990`。这是对论文 §3.1 采集路径的公开对照。 [论文 §3.1](https://arxiv.org/html/2503.23076v1#S3.SS1) · [Dhrystone 重放](../../derived/dhr_archive_replay.json) · [Huffbench 原始轨迹归档](../../raw/P4/huff_dynamorio_capture.tar.gz)

| Huffbench 测量区证据 | 逐条一致 |
| --- | ---: |
| 指令地址、长度和分支分类，含不额外取指的重复记录 | 97,563 |
| 实际取指 | 96,001 |
| 条件分支方向 | 19,175 |
| 已走分支的目标 | 11,807 |
| 访存类型、大小和地址 | 33,283 |
| 其中使用同一偏移校验的栈地址 | 32,209 |
| `REP STOSQ` 指令及实际写入 | 6 条指令，1,568 次八字节写 |

独立的 DynamoRIO `basic_counts` 确认全程序 1,562 次无额外取指的迭代。逐条解析时使用原生虚拟地址，QEMU 地址偏移只用于比对。按相同 ELF 复用静态指令元数据，从两种采集记录重算的 97,563 个依赖集合一致。 [逐条对照](../../derived/huff_trace_parity.json) · [原始官方计数](../../raw/P4/decode_huff_counts.log)

## 为什么做这组对照

开关预取分别给两种轨迹做完整解析，核实正式采集可以进入现有按资源求性能界和提取特征的流程。每档两种来源得到的 14 组逐窗口资源结果与 3,873 列模型输入完全相同。开启预取后，资源结果相同，特征向量中两列配置标志发生变化。公开 gem5 O3 的周期参考来自同一个 ELF 的封存原始统计，重新校验了周期、取指对齐和预取器配置。 [四档资源原表](../../derived/huff_resources.json.gz) · [比较和 O3 标签](../../derived/huff_analysis_comparison.json)

| 预取配置 | QEMU 同页候选 | DynamoRIO 同页候选 | 两种轨迹的解析缓存插入与后续命中 | gem5 O3 预取发出数 | gem5 O3 周期 |
| --- | ---: | ---: | --- | --- | ---: |
| 关闭 | 0 | 0 | 0 次插入，0 次命中 | 预取器关闭 | 123,471 |
| 度数 4 | 4,506 | 4,219 | 各插入 3 次，命中均为 0 | 0 | 123,471 |

页过滤前两种来源均提出 4,536 个候选，逐访问的相对候选地址一致。两次运行的栈落在页内不同位置，4 KiB 页限制拦下的候选分别为 30 和 317 个。这解释了 287 个候选的差额。解析器按顺序处理访问，三次插入的计数与 O3 中实际发出的请求存在差异，Huffbench 此例没有得到可观测的预取性能收益。 [页过滤复算](../../derived/stride_page_diagnostic.json)

复用已修正的 gem5 AtomicSimpleCPU，对同一区域重新获得公开 TAGE 输入。旧版统计 3,270 次误判，修正后为 1,227 次，分母均为 20,750，修正值约为 5.91%。原生轨迹的架构条件分支为 19,175 条。按 gem5 公开 REP 微码的初始判断和迭代回跳计算，可解释差额中的 1,574 条，仍有 1 条未逐条定位。当前特征沿用同一仿真器的提交数和误判数。集成修正后，两种预取档的旧归档特征各有一列更新。 [gem5 原始统计](../../raw/P4/atomic_stats.txt.gz) · [TAGE 和 REP 微码对照](../../derived/huff_analysis_comparison.json) · [顺序提交修正](../../../20261128-wm-chiplet-p4-concorde-branch-fix/phases/P4/PHASE_REPORT.md)

## 预算和后续

- 冻结一条 CPU 执行通道，实际运行一次原生校验、一次官方采集、三次官方解码或计数、一次修正后的顺序 TAGE 回放和四次完整解析。页过滤诊断仅遍历两份封存轨迹。复用两个 O3 周期参考。本轮未新增模拟器构建、O3 仿真、训练或下载。 [冻结预算](../../configs/BUDGET_LOCK.json) · [页过滤诊断预算](../../configs/STRIDE_CHECK_LOCK.json) · [命令与耗时](../../commands.log) · [实耗](../../derived/BUDGET_USED.json)
- 初次恢复脚本因系统 Python 3.8 缺少 `hashlib.file_digest` 退出，改用流式哈希后恢复。原日志保留。精简工具包缺少调试版和 32 位组件，64 位发布版的正式采集和解码通过。复算后核对新压缩归档内的每个文件，再清理本轮临时目录，新增保留约 2.5 MiB。当前工作区的 Git 提交与差异无法读取。 [失败日志](../../raw/P4/stage_archives.log) · [独立核对](../../derived/independent_huff_verification.json) · [Git 日志](../../environment/git_status_error.txt) · [清单](../../manifest.json)
- 公开预取机制下一步使用已验证有实际预取的 `fp_stream`，用同一段程序对照官方采集、顺序解析及 gem5 O3 请求和周期。作者 Concorde 源码、原始参考标签和私有时序后端仍缺，P4 保持 `partial`。论文主要实验按整体验收表分别记录。 [既有正对照](../../../20261127-wm-chiplet-p4-concorde-paper-repro/derived/round_1_mechanisms.json) · [整体验收](../../REPRODUCTION_AUDIT.md)
