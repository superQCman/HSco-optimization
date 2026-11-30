# P4 · 完整 CoreMark 功能回放与轨迹验收

完成了论文表 2 所列 CoreMark 的完整单迭代功能运行。原生 POSIX 控制、带计时标记的同源码版本、DynamoRIO 下的原生执行，以及 gem5 顺序回放均报告相同的五项校验值。顺序回放覆盖完整 ROI。实际原生采集在结束标记前触及预算，完整 CoreMark 的 CPI 和硬件排序仍待验证。 [论文](https://arxiv.org/html/2503.23076v1) · [EEMBC 固定版本](https://github.com/eembc/coremark/tree/1f483d5b8316753a742cbf5590caf5bd0a4e4777)

## 本轮完成及原因

- 从工作区原有的官方源码压缩包复原了主程序和链表模块，与已有矩阵、状态机和工具函数一起编译。五个核心 C 文件符合上游公布的 MD5。快照内 `coremark.h` 的 MD5 与清单不一致，其文件 SHA256 与此前归档记录一致。编译使用了原样的上游主程序及三个算法，实现计时标记和标准输出适配的是移植层。 [源码和 ELF 身份](../../derived/binary_identity.json) · [官方构建](https://github.com/eembc/coremark/blob/1f483d5b8316753a742cbf5590caf5bd0a4e4777/Makefile)
- 固定 2,000 字节和一次迭代。官方控制及 ROI 版本均报 `seedcrc=e9f5`、`crclist=e714`、`crcmatrix=1fd7`、`crcstate=8e3a`、`crcfinal=e714`。一次迭代用于功能和 CPI 对齐，日志保留了官方跑分时长条件未满足的信息。 [POSIX 输出](../../raw/P4/native_official_posix.log) · [ROI 输出](../../raw/P4/native_coremark_roi.log)
- 原生轨迹已观测到 `iterate` 进入一次、链表内核两次、矩阵与状态机各四次。LLVM 和 DynamoRIO 共同核对了 **361,559** 条指令的字节长度、分支类型、访存方向与宽度，以及 **55,498** 个有可用后继的条件分支。原生地址和分支信息均来自真实捕获。 [原生解码验收](../../derived/native_operand_audit.json)
- 顺序 gem5 TAGE 在同一 ELF 的两个计时标记间提交 **375,740 条指令**（含 3 条控制指令），执行 **663,451 个微操作**。条件分支统计为 **975 / 57,923**，误判率 **1.68%**。这组数据提供完整计数和分支输入，目标硬件时延仍需要 O3。 [顺序回放证据](../../derived/atomic_full_mark.json) · [独立复算](../../derived/verification.json)

## 轨迹缺口

原生采集的配置窗口为 360,000 条。工具实际输出 361,559 条，其中 14,364 条在 ROI 前，主区间取得 **347,195 条**且缺少结束标记。按 gem5 计数扣除控制指令，主区间参考规模约为 **375,737 条**，原生轨迹差约 **28,542 条**。原始和转换后的二进制 trace 均归档，前缀的压缩二进制归档为 237,243 字节。 [捕获覆盖](../../derived/trace_coverage_audit.json) · [原始二进制归档](../../raw/P4/coremark_native_dr.tar.gz)

QEMU 保存了 220 MiB 原始字节量后触及上限，其主区间的 186,457 个 PC 快照可依序匹配到原生轨迹。采集命令漏加了旧流程使用的 `nochain`，首个逐条差异出现在第 59 条，当前匹配只能说明有序子序列。两个采集队列的冻结次数已用完。 [QEMU 日志](../../raw/P4/capture_coremark_qemu.log) · [覆盖记录](../../derived/trace_coverage_audit.json)

已冻结六个候选，包括两档缓存上的 6／36 项队列，以及单独变化预取和 ROB 的配置。完整特征提取、模型预测封存和六档 O3 评分均为待执行状态。前轮 CoreMark 矩阵内核的低 CPI 误差尚无完整程序的验证。 [候选配置](../../configs/GRID.json) · [阶段状态](phase_status.json)

## 复算与下一轮

本轮进行了四次编译调用、两次原生控制、各一次 QEMU 与 DynamoRIO 采集及一次 gem5 顺序回放。编译适配的首轮失败与修复均留在命令记录。累计计入约 107 秒，新增留存约 9.5 MiB，低于 16 MiB 冻结上限。本轮未新增下载，未设时间上限。工作区 Git 元数据不可读，已保留诊断和源文件身份。 [命令](../../commands.log) · [预算用量](../../derived/BUDGET_USED.json) · [文件清单](../../manifest.json)

下一轮在同一 ELF 上冻结采用二进制归档和流式解码的采集预算。以顺序回放的完整指令数为依据设置窗口，核对起止标记和逐条提交序列。完成后用冻结模型先封存预测，再跑六档 O3，继续验收完整 CoreMark 的绝对 CPI 与配置差值。作者原版代码、权重、私有参考和论文原始数值仍待验收。 [全局复现验收](../../REPRODUCTION_AUDIT.md)
