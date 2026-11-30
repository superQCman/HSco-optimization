# Concorde 小规模复现的 Load Queue 对照

本轮目标是解释上一轮 Load Queue 归因判反的原因，并用全新的访存程序检验预测能否区分队列档位。公开 x86 对照已经完成，P4 仍为 `partial`。[上轮主实验](../../../20261127-wm-chiplet-p4-concorde-paper-repro/phases/P4/PHASE_REPORT.md) · [Concorde §5–6](https://arxiv.org/pdf/2503.23076#page=8)

## 完成的实验

- 用相同的公开 gem5 X86 O3 二进制完成 36 个周期对照。32 个是四条未见轨迹 × 两档缓存 × 四档 Load Queue。四条轨迹包括单条依赖链、八条独立链，以及同一 HPCG 稀疏矩阵乘向量内核的两种列布局。两种矩阵布局得到同一个正确结果。96 个内部网格行用于规模控制。四条足够分别检验串行依赖、访存并行和布局变化，两种 HPCG 布局属于同一个程序族。[案例冻结](../../configs/STUDY_CASES.json) · [原始功能校验](../../derived/functional_checksums.json) · [HPCG 3.1 官方发布](https://www.hpcg-benchmark.org/software/index.html)
- 先复算了旧模型在归档 26 个样本的全部预测，最大绝对 CPI 差为 0。随后在 O3 运行之前封存两个模型的 36 组预测。重建只读上轮允许训练的 72 个标签，本轮新周期没有进入训练。两个模型各判断对 8 个对照中的 5 个，均漏掉了两个周期精确持平的串行对照。Load Queue 解析分项的方向覆盖是 6/8。初版／扩展版在 16 个 HPCG 硬件点上的 CPI 平均绝对百分比误差是 38.52%／43.34%。HPCG 小队列额外带来 2.57–3.78 CPI，扩展模型只预测了 0.040–0.046 CPI。[提前封存的预测](../../derived/prediction_seal.json) · [各档位和预测误差](../../derived/load_queue_study.json)
- 新增的四个 O3 运行沿用上轮同一个可执行程序。逐项比较完整有效配置，干预只增加 L1 数据缓存的 MSHR。该参数限制缓存能同时跟踪多少个未完成的缺失。每个 MSHR 档内只改 Load Queue 深度，保留相同指令数和程序输出。[原始仿真归档](../../raw/P4/gem5_reference_files.tar.gz) · [归档内容与哈希](../../raw/P4/gem5_archive_index.json)

| L1D / L2 容量 | MSHR | LQ 56 周期 | LQ 10 周期 | LQ 10 CPI 减 LQ 56 CPI |
| --- | ---: | ---: | ---: | ---: |
| 64 KiB / 512 KiB | 8 | 273,242 | 268,638 | −0.07339 |
| 64 KiB / 512 KiB | 32 | 144,738 | 227,207 | +1.31452 |
| 16 KiB / 64 KiB | 8 | 285,471 | 278,361 | −0.11333 |
| 16 KiB / 64 KiB | 32 | 144,754 | 236,056 | +1.45531 |

每格 62,737 条提交指令，CPI 为周期除以提交指令数。MSHR 为 8 时，两档缓存的小队列都减少了从 Load Queue 发往缓存的拒收次数。MSHR 为 32 时，四格因 MSHR 耗尽而被阻塞的事件均为零。小队列仍有大量队列满事件，两档缓存的总周期都上升。扩展模型在两档缓存只预测 +0.01913 和 +0.00885 CPI，当前公开实现的输入不包含 MSHR，无法区分这两组对照。该反转的结论限于所测程序与配置。原始缺失的可选统计保持 `null`。[归因、干预与原始计数](../../derived/load_queue_study.json)

## Figure 11 和速度

从上一轮 44 个留出点中取得 41 个有有效 load 计数的点，其已提交需求 load 延迟样本数与功能轨迹的 load 数匹配。用 gem5 从第一次发射到唤醒依赖项的平均延迟除以静态缓存平均访问代价。在已见程序、新硬件的独立子集中，比值 1.1 到 1.5 的四点平均 CPI 误差为 2.16%，比值至少 1.5 的十一点为 9.78%。这一对照只有 load 的聚合统计。论文 Figure 11 的逐指令执行时间口径仍待复做。当前 gem5.fast 的命令行确认未启用跟踪。[计算与分桶](../../derived/load_latency_tail.json) · [跟踪能力原始日志](../../raw/P4/debug_capability.log) · [Concorde §5.2.1](https://arxiv.org/pdf/2503.23076#page=9)

对八组缓存与轨迹组合，复用与 Load Queue 无关的解析分项，只重新计算变化的队列相关特征。四档全量重算共 66.63 秒，复用共 20.38 秒，约 3.27 倍。32 个点的全部 3,873 个模型特征及资源分项逐项相等。计时范围为缓存分析与解析特征，不含采集、TAGE 仿真和模型推理。[逐样本一致性和计时](../../derived/exact_feature_reuse.json)

## 为什么做以及下轮目标

平均 CPI 误差与设计档位方向需要各自验收。此次固定缓存、队列和 MSHR 逐项变化，说明模型仅调整训练权重仍无法区分缺少硬件输入的两次实验。后续先补低存储的逐指令参考计时，并在另一族未参与训练的公开程序上复检 CPI、部件归因和曲线方向。作者原版实现、原始标签以及 ARM N1／TAO 环境仍未取得。最终目标是让 CPU 解析模型给出可信的 DSE 筛选依据，异常和边界点交由 gem5 实验校验，再与 NPU 模型及系统时序对接。当前芯粒目标时序仍为 `uncalibrated`。[阶段状态](phase_status.json)

## 预算与复算

本轮完成 36 次 O3 和 4 次 Atomic，新增训练标签为 0，恢复旧模型权重 1 次。首次 Atomic 启动将 gem5 进程列表误当成单个对象，4 次在仿真实例化前退出。保留报错和空统计，改为访问列表元素后完成原定 4 次参考。保留 80,532 个功能采样点和 84,078 字节官方源码下载。无墙钟上限，新增留存约 14 MiB。完整暂存峰值未直接采样。当前工作区看不到 Git 元数据，输入和脚本按 SHA-256 留档。[冻结预算](../../configs/BUDGET_LOCK.json) · [实际消耗](../../derived/BUDGET_USED.json) · [未初始化失败记录](../../derived/serial_preinit_failures.jsonl) · [运行索引](../../manifest.json)

归档中 160 个配置、统计和校验文件逐个核对哈希，16,613,360 字节无损压缩到 1,551,850 字节。可在本轮目录运行 `tar -xOf raw/P4/gem5_reference_files.tar.gz raw/P4/mshr_larger_q56/stats.txt`，取与 ROI tick 差匹配的统计段，以 `system.cpu.numCycles / simInsts` 复算。MSHR 为 8 的旧周期来自上轮只读归档，其中配置的绝对输出路径仅用于区分各次运行。首次证据复核遭遇系统 schema 库版本差异，复用本地兼容的校验器完成，仿真制品保持原样。[旧归档索引](../../../20261127-wm-chiplet-p4-concorde-paper-repro/raw/P4/gem5_archive_index.json) · [本轮复核日志](../../raw/P4/close_study_retry.log) · [实际命令](../../commands.log) · [命令耗时账本](../../cost_ledger.csv)
