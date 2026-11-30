# P4 · Concorde 官方 DynamoRIO 轨迹链复现

## 目标和做法

论文 §3.1 用 DynamoRIO 的 drmemtrace 记录执行指令与访存。本轮在同一份已验证的 Dhrystone ELF 上运行官方 DynamoRIO 11.2.0。它是冻结的公开版本，作者版本未披露。程序未重新编译，采集和原生执行产生相同的校验值 `07936f76`。用官方离线解码器读取 trace version 7。 [论文 §3.1](https://arxiv.org/html/2503.23076v1#S3.SS1) · [官方 11.2.0](https://github.com/DynamoRIO/dynamorio/releases/tag/release_11.2.0) · [输入与区域](../../configs/FROZEN_TRACE_COMPARE.json)

## 同一条程序的逐条核对

官方解码得到单线程共 111,659 条指令，其中有 182 条区域前指令、111,466 条测量区指令、11 条区域后指令。区域基于同一 ELF 的 `roi_begin` 和 `roi_end` 地址。先记录实际虚拟地址，再用首条调用的栈写入为锚点核对偏移，保持固定 ELF 段地址逐条精确核对。 [原始 DR 输出](../../raw/P4/drmemtrace_view_1.txt.gz) · [逐条指标](../../derived/dynamorio_qemu_parity.json)

| 区域证据 | 对齐实数 |
| --- | ---: |
| 指令地址和长度 | 111,466/111,466 |
| 分支分类 | 111,466/111,466 |
| 条件分支方向 | 16,809/16,809 |
| 已走分支的目标 | 17,659/17,659 |
| 访存方向和字节数 | 40,314/40,314 |
| 固定 ELF 段的绝对地址 | 17,514/17,514 |
| 按同一栈偏移对齐的数据地址 | 22,800/22,800 |

读取官方解码文本时，窗口标记会在下一条记录前留下额外的数字前缀。第一次比较因此停止，修复后直接复算同一份封存输出，未重采集。整个区域最终无字段冲突。 [最初比较日志](../../raw/P4/compare_dynamorio_with_qemu.log) · [成功比较日志](../../raw/P4/compare_window_prefixed_trace.log)

## 接入既有 Concorde 解析

按执行 PC 复用同一 ELF 的 351 个 LLVM 静态指令模板。动态访存、分支方向和执行顺序来自正式 DR 采集。使用旧的依赖生成函数重新计算，111,466 个依赖集合均与 QEMU 归档一致，并核对区域前的 73 次数据访问。解析实际使用 DR 的原始虚拟地址。顺序 TAGE 比例来自已有同 ELF、同区域的公开 gem5 档案，当前对照验证的是轨迹输入与资源计算的一致性。 [DR 归一化记录](../../derived/dynamorio_concorde_trace.json.gz) · [分析冻结](../../configs/DR_ANALYSIS_LOCK.json)

同一档配置下，步幅预取关闭和 degree 4 两种设置各自的全部 14 组资源结果及 3,873 列特征与 QEMU 输入逐项相同。三次新解析用时 38.54 秒，预取关闭的 QEMU 样本复用已验证输出。这个 Dhrystone 区域的预取候选和插入均为 0，下一组需用有实际插入的公开程序。 [资源与特征结果](../../derived/dynamorio_resource_parity.json) · [独立复算](../../derived/independent_dynamorio_check.json)

## 制品、预算和剩余工作

- 公共 DynamoRIO 源码收到 19,383,803 字节。elfutils 完整包触及 8 MiB 容量限制时停止，使用已收到的部分并按官方提交逐一核对了 637 个所需文件。所用的是作者项目固定的依赖提交。未安装或升级系统依赖。 [主源码](../../derived/dynamorio_source_identity.json) · [依赖校验](../../derived/elfutils_source_identity.json)
- 首次编译在周期性检查到临时空间超限时停止，清理前为约 390.2 MiB，比冻结的 384 MiB 多约 6.2 MiB。去掉本轮临时压缩副本和调试数据后，在原预算内续编，第二次观察峰值约 319.2 MiB。原始命令和失败日志均保留。 [临时空间复算](../../derived/scratch_recovery.json) · [预算](../../derived/BUDGET_USED.json)
- 保留原始采集和解码制品、压缩运行工具包及依赖校验。首次解包后的完整解码调用失败，目录名以 `/trace` 结尾会触发官方工具的另一路径规则。修正了归档验证流程，独立解包并核对所有文件哈希，两个程序入口已确认可加载。完整解包重放在本轮尚未通过，已用完两次解码调用额度。只清理本轮临时构建目录。当前环境的工作区 Git 元数据不可读。 [归档及成员哈希](../../derived/trace_and_runtime_archives.json) · [首次回验日志](../../raw/P4/decode_retained_archive_counts.log) · [解包检查](../../derived/archived_layout_check.json) · [实际命令](../../commands.log)

下一轮将复用该工具包，先以正确的目录结构验证原始归档重放，再在已有预取插入和 REP 事件的 Huffbench 公开轨迹上比较实际采集和解析。作者的处理代码和同版参考仍需取得。本阶段提供了一条公开工作负载上的官方采集至解析链，论文的完整 CPI 精度、泛化、速度和消融仍按各实验单独验收。 [整体验收表](../../REPRODUCTION_AUDIT.md)
