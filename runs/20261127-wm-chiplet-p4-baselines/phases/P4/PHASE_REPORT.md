# P4 阶段报告

**状态为部分完成。** Sparseloop 的一个作者用例复现通过，随后跑通一个真实 TD-MPC2＋AdaReP 尾块的计数对照。CPU 取得匹配本机实测环境的库版本和指纹，gem5 构建因本轮时限中止。目标联合时延、RTL 和 PPA 仍待验证。

## 完成了什么

| 检查 | 结果 | 证据范围 |
|---|---|---|
| Sparseloop MICRO 2022 表 7 的 Eyeriss alexnet_conv1 | 本轮输出与作者参考均为 2,838,528 周期、437,133,312 次计算。DRAM 权重读 1,115,136 次、输入读 776,160 次、输出更新 455,197 次，逐字段一致 | 固定的公开复现用例，使用作者原始映射及 ERT／ART |
| 真实 Walker GEMM 尾块 | P3 配置 A，逻辑算子 5、计算事件 85，形状 M=1、N=128、K=24。两边均为 3,072 次 MAC，输入读 96 B、权重读 12,288 B、结果写 512 B | 真实轨迹上一个固定输出驻留映射的计数。偏置 512 B 与对应 DMA 事件单独记录在 P3 展开中 |
| gem5 v24.1.0.2 | 下载并校验源码，隔离构建在 1,111.629 秒返回超时码 124，未生成 gem5.fast | 构建产物和签名已保存。缓存 O3 样例、CPU 顶会制品与目标 LayerNorm 时序均未运行 |
| 真实 CPU 片段准备 | Walker 层归一化事件 10，带仿射的 1×512 输入。既有实测镜像内 PyTorch 为 2.7.1+cu128，主机能力报告 AVX512，已取得 libtorch_cpu.so 指纹 | 库身份和主机能力检查，尚未取得该调用实际执行的指令序列或周期 |

Sparseloop 复现按作者制品的 Git 子模块指向定位到 Timeloop 1eb0fd0a62fea1f3df4580a1b6c7ae6238772fbb。使用本机 GCC 9 和隔离解包的依赖动态构建，读取原始 ERT／ART。自动能耗表生成未参与运行。[作者制品](https://github.com/Accelergy-Project/micro22-sparseloop-artifact/tree/de0374aa00fdf23c1fe5b0715ceb1cbada6d9661) · [依赖提交](../../sources/sparseloop_revisions.txt) · [作者对照数据](../../derived/sparseloop_comparison.json)

第一次 gem5 构建把输出解析到了项目根目录，发现后中止本轮进程，把新生成的目录归档到运行目录，再从隔离源码目录启动。Timeloop 的第一次本地构建在 SCons 的 CPPFLAGS 配置阶段退出，改用编译器的本地 include 和 library 路径后通过。真实片段采用稠密统计格式，修正读取器后复核同一次运行的原始统计。原试次和诊断均保留。[gem5 初次构建](../../raw/P4/gem5_build.log) · [隔离构建](../../raw/P4/gem5_build_isolated.log) · [Timeloop 构建](../../raw/P4/timeloop_build_isolated.log) · [真实片段对照](../../derived/npu_fragment_comparison.json)

## 为什么做

先用同一公开版本和作者的参考输出确认工具可复现，再检查它能否读取项目实际分块。这让计算和搬运量可以逐项核对。真实尾块的 Timeloop 汇总是 192 个解析周期，P3 原估值是 433 个含阵列波次及偏置的未标定周期。填充／排空、供数、DMA 和等待各自需要匹配的时序参考。两档 SRAM 的执行时间继续标为 uncalibrated。[原始真实片段](../../configs/REAL_FRAGMENTS.json) · [稠密模型统计](../../raw/P4/npu_fragment_output/timeloop-model.stats.txt)

## 接下来怎么做

1. 新的 CPU 构建队列冻结预算后，复用保存的源码与增量对象，先完成固定的带缓存 x86 O3 单核样例，再核对所选 LayerNorm 的实际实现和指令覆盖。
2. 为事件 85 和 DMA 事件 84、86 取得匹配 FP32 输出驻留的独立时序依据，比较同一输入的接受、最后结果、供数停顿和请求完成边界。通过局部留出后再考虑回填 P3。Concorde 作者实现和匹配参考数据的可获得性仍待核实。

## 最终目标推进到哪里

NPU 这一路已经建立了**作者制品复现 → 真实 WM 事件 → 外部解析计数**的可复算连接。CPU 详细仿真、芯片时序、DMA／D2D／DRAM、整段验证和 PPA 都仍是候选选型前的依赖。当前执行证据来自 TD-MPC2＋AdaReP，Cosmos＋WorldCache 与 WorldParticle 的真实联合选型在后续阶段。

## 运行与预算

- 冻结前核验工作区 Git 元数据缺失，保留输入指纹及阶段快照。原始实验、计划快照和两个源工具均有记录。[manifest](../../manifest.json) · [能力清单](../../CAPABILITY_MATRIX.csv)
- Sparseloop 作者用例和真实片段各运行 1 次。gem5 仿真、真实 LayerNorm 计时、GPU、RTL、综合、整段重放和参数晋升均为 0 次。缺失的目标时延及能耗保留为空。
- gem5 两次构建合计墙钟上界 1,176.630 秒，低于冻结的 1,200 秒。Timeloop 两次构建合计 100.036 秒。截止片段复核，已测子进程约 1.258 CPU 核小时，第一次 gem5 构建和容器内部 CPU 时间未完整计入。峰值已测 RSS 为 1,669,056 KiB。[冻结预算](../../configs/BUDGET_LOCK.json) · [实际预算](../../derived/BUDGET_USED.json) · [逐命令成本](../../cost_ledger.csv)
- 全部模型调用的实际参数、输出、构建中止和恢复步骤可查。[执行命令](../../commands.log) · [阶段状态](phase_status.json) · [复核入口](../../REPRODUCE.md)
