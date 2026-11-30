# P4 · 完整 CoreMark 的独立留出测试

本轮复用了 EEMBC CoreMark 的 2 KB 性能配置，共运行一轮并检查全部五项 CRC。训练归档包含 CoreMark 的矩阵和状态子内核，完整循环及其新测周期标签全部留出。这能检验此前矩阵内核的低误差能否迁移到包含链表、矩阵、状态机的完整执行。单轮是为了控制数据量，EEMBC 正式性能评分要求更长的执行。 [CoreMark 代码身份](../../../20261128-wm-chiplet-p4-concorde-full-coremark/derived/binary_identity.json) · [论文表 2](https://arxiv.org/html/2503.23076v1#S4) · [训练数据量前轮](../../../20261128-wm-chiplet-p4-concorde-training-scale/phases/P4/PHASE_REPORT.md)

## 轨迹、TAGE 与预取

- 原生 DynamoRIO 与 QEMU 逐条对齐完整测量区的 375,737 条指令和退出 PC。原生访存记录保留了 62,912 次读和 22,115 次写。加上 14,364 条预热指令，共核对了 390,101 条指令的长度、分支类型和访存宽度与方向。当前原生与 QEMU 的五项 CRC 均等于已有 Atomic 参考和六档新 O3 参考。 [原生证明](../../derived/complete_trace_proof.json) · [独立 QEMU 证明](../../derived/qemu_roi_proof.json) · [六档提交对齐](../../derived/o3_replay_proof.json)
- 原生文本视图的调用未返回可解析的版本记录。冻结的采集和官方工具调用队列按原上限结束。另冻结一次归档验读，按 DynamoRIO 公布的 12 字节结构读取已转换成员，并用官方计数、上一轮的 361,559 条文本记录及独立的完整 QEMU 序列核对。保留了失败原件。逐窗诊断首次启动遇到主机 Python 的 `zip(strict=True)` 兼容性问题，改为显式检查列长度后，复用全部原件完成诊断。 [原始文本视图失败](../../raw/P4/qualify_complete_coremark_trace.log) · [归档核对预算](../../configs/CANONICAL_ARCHIVE_AUDIT_LOCK.json) · [兼容性失败日志](../../raw/P4/localize_coremark_window_deltas.log) · [DynamoRIO 格式](https://dynamorio.org/page_debug_memtrace.html)
- 沿用已有逐资源解析，六档分别生成 940 个窗口的 14 项资源开销和 3,873 列融合特征。复用已校验的顺序 TAGE 输入，统计为 975/57,923 次失误，约 1.68%。度数 4 的解析分支给出 2,672 个候选地址和 10 次缓存插入，有用命中为 0。同一 CoreMark 的 O3 配置开启了步幅预取，实际发出请求为 0。此前的公开浮点流正对照已观测到 O3 发出 356 个请求和 92 个用到的请求。解析缓存插入和 O3 发出的请求有各自的计数口径。 [资源汇总](../../derived/analytical_resource_proof.json) · [CoreMark O3 统计](../../derived/reference_larger_q36_stride4.json) · [可验证的预取正对照](../../../20261128-wm-chiplet-p4-concorde-dynamorio-stride/phases/P4/PHASE_REPORT.md)

## 六档 CPI 与硬件差异

三个既有训练条件各重建三个种子。所有状态哈希及过去 225 个留出 CPI 输出完全相等。选择 72 条／300 轮作为基线，96 条／1,521 轮对应前轮低矩阵误差的配置，120 条／1,521 轮使用最多的旧标签。九个模型的本轮 54 个预测先封存，再取得六档新 O3 标签。CPI 的分母是含 3 条计时控制指令的 375,740 条 gem5 提交指令。 [预测封存](../../derived/prediction_seal.json) · [原始预测](../../runtime/outputs/coremark_frozen_predictions.json) · [有效配置](../../../20261128-wm-chiplet-p4-concorde-full-coremark/configs/GRID.json)

| 训练标签／轮数 | 三种子平均 CPI 误差 | 周期差达到 1% 的配对中各种子排对数 |
|---|---:|---|
| 72／300 | 38.33% | 0、2、0／8 |
| 96／1,521 | 42.20% | 0、3、7／8 |
| 120／1,521 | 43.43% | 8、7、6／8 |

以下配对均使用实际生效配置核验单项变更。预测变化为 120 标签组的三个种子平均值。

| 变更 | gem5 O3 周期 | gem5 变化 | 融合预测变化 |
|---|---:|---:|---:|
| 大缓存 Load Queue 6→36 | 275,207 → 264,772 | −3.79% | +0.14% |
| 小缓存 Load Queue 6→36 | 275,207 → 264,772 | −3.79% | +0.16% |
| 大缓存、36 项队列、预取度数 0→4 | 264,772 → 264,772 | 0.00% | +0.19% |
| 大缓存、36 项队列、ROB 112→64 | 264,772 → 265,680 | +0.34% | −0.20% |

Load Queue 独立解析的窗口周期之和随 6→36 项由 41,944 降到 6,992。逐窗取最大项时，队列在两档的 940 个窗口均未成为最大项，取指缓冲在其中 760 个窗口为最大项。gem5 在 355 个窗口观察到周期变化，总计少 10,435 周期。6 项队列档报告 25,198 次队列满事件，36 项档未输出该统计，保留为空。解析资源界单独对六档的 CPI 平均误差为 1.32%，八组具有区分度的周期排名全部未命中。绝对误差与硬件排序需要各自复核。 [配对和分项](../../derived/coremark_holdout_summary.json) · [逐窗周期差](../../derived/coremark_window_pair_residuals.json.gz) · [54 项 CPI 表](../../derived/coremark_cpi_comparison.csv) · [独立复算 135 个配对](../../derived/verification.json)

## 费用、边界与下一步

完成 1 次原生采集、1 次 QEMU 采集、6 档解析、9 个既有模型重建和 6 档新 O3。六档逐资源开销提取用时约 217.81 秒。开启提交探针的 gem5 测量区墙钟累计约 13.76 秒。两项计时格式和范围见原始证据。预先准备的固定特征查询和首次完整成本的速度对照由前轮独立测量。原始与派生数据使用 gzip，新增留存控制在冻结的 16 MiB 内，未设运行时限。当前工作区的 Git 命令无法取得提交和补丁，用输入及制品哈希记录本次身份。 [先前速度口径](../../../20261128-wm-chiplet-p4-concorde-speed-scale/phases/P4/PHASE_REPORT.md) · [准确预算实耗](../../derived/BUDGET_USED.json) · [命令和原始输出位置](../../commands.log) · [文件清单](../../manifest.json) · [Git 诊断](../../environment/git_capture_error.txt)

完整 CoreMark 已通过功能链和对照流程的验收。论文的原始 2.03% 平均误差属于另一组程序与架构，本轮的融合预测达不到这一幅度。作者实现、权重、原始周期标签和私有参考模拟器仍缺。P4 的 Concorde 复现保持部分完成。后续先围绕 6→36 项队列在第 11 个编号窗口等已定位的实际周期差，用归档提交记录及 gem5 的访存和重命名统计核对解析哪里漏掉了队列压力。针对已确认的差异复核论文算法和接口，再用独立程序验收 CPI、排序和配对差。最终目标是获得能解释 CPU 硬件变量、能由详细仿真回验的时延模型。 [本地与论文验收](../../REPRODUCTION_AUDIT.md) · [阶段状态](phase_status.json) · [论文图 5–7](https://arxiv.org/html/2503.23076v1#S5.SS1)
