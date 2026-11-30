# P4 · TD-MPC2＋AdaReP 同一 CPU 区段的三方计时

同一二进制、同一输入和同一计时区段下，每次 LayerNorm 的 **Concorde 预测为 2.311 µs，gem5 O3 仿真为 2.497 µs，Xeon 原始实测中位数为 2.124 µs**。以 gem5 为参照，Concorde 少算 2,963 周期，低估 **7.42%**。以 Xeon 原始实测为参照，Concorde 和 gem5 的时延分别高 **8.83%** 和 **17.55%**。[结果与可复算公式](../../derived/THREE_WAY_COMPARISON.json)

## 选择的真实轨迹与计时边界

重放 Walker-walk、seed 106 的 CPU 控制器第 0 步，沿用原观察、TD-MPC2 权重、AdaReP 参数与 FP32。重放的动作哈希、分支和游标与历史 Xeon 轨迹匹配。选择监控阶段 P3 逻辑事件 10 对应的 affine LayerNorm，输入形状为 1×512，epsilon 为 1e-5。捕获的激活、缩放和偏置三份张量哈希全部与历史记录匹配。此次完整 CPU 控制器步骤用于提取与校验真实操作数。[轨迹、场景与逻辑事件](../../configs/TRACE_IDENTITY.json) · [本轮捕获证据](../../raw/P4/real_roi_provenance.json)

计时对象是 PyTorch 2.7.1 ATen FP32 单行算法的 SSE2 独立编译版，沿用官方 RowwiseMoments 和 map3。编译时使用默认 CPU 能力，固定到本次形状。原 PyTorch 在 Xeon 上自动选择 AVX512。历史计时覆盖框架调度、张量分配与调用开销。本轮在统一的内核入口与退出标记之间计时，每批预热 8 次、连续测量 8 次，单线程执行。QEMU、gem5 O3 与 Xeon 的同一 ELF 输出逐位一致。独立内核的 514 个 FP32 结果均通过原 ATen 调用和独立 FP64 参考的数值校验。相对原 ATen，归一化输出的最大绝对差为 \(9.54\times10^{-7}\)，两个辅助输出也一并校验。[ATen v2.7.1 CPU 内核源码](https://github.com/pytorch/pytorch/blob/v2.7.1/aten/src/ATen/native/cpu/layer_norm_kernel.cpp) · [本轮内核](../../sources/aten_fp32_row.cpp) · [数值验收](../../derived/arithmetic_parity.json)

## 三方可复算对照

| 同一内核 | 8 次合计（µs） | 每次（µs） | 区段周期 |
| --- | ---: | ---: | ---: |
| Concorde | 18.4915 | 2.3114 | 36,983 |
| gem5 O3 | 19.9730 | 2.4966 | 39,946 |
| Xeon Platinum 8160 原始墙钟 | 16.9910 | 2.1239 | 未采集 |
| Xeon 扣除空计时中位数的敏感性估计 | 14.6970 | 1.8371 | 未采集 |

预测沿用已锁定的 \(B+R-H\)。QEMU 功能流提供实际指令与访存地址，公开 gem5 的 x86 解码器和 TAGE 离线顺序处理，时钟停在 0 tick。对需要分拆的 SSE 指令，用已验证的宽度将实际的 16 字节范围分解为两份 8 字节事务。模型用可检查的页偏移映射，保留 L1 行索引。ADDSS 在 gem5 解码中会读取 8 字节，本模型对这个指令按其 x86 语义的 4 个字节建模。该差异在测量区段内出现 64 次。三个后端系数沿用此前 32 个开发点确定的值，新增拟合 0 次。模型、输入和预测都在 Xeon 正式计时及 O3 运行前封存。[功能流与规则](../../raw/P4/offline_state/files.json) · [微操作和访存核对](../../derived/serial_input_parity.json) · [预测封存](../../derived/prediction_seal.json)

Concorde 和 gem5 共用固定 2.0 GHz 单核公开 O3 配置。L1I 和 L1D 为 32 KiB，L2 为 1 MiB、16 路，另外沿用公开 O3 的 TAGE、112 项 ROB、35 项加载队列、32 项写队列与关闭的步幅预取。末级缓存和流水线由公开 O3 配置给出。本机 Xeon 单线程绑定到逻辑 CPU 29，频率随系统调节，实际计量是墙钟。41,579 条正文指令的 PC 与每条指令包含的写微操作数全部匹配。gem5 统计包含三条区段标记相关的宏指令，逐类提交微操作总数也吻合。36,983 和 39,946 分别乘以 0.5 ns 得到上表的 18.4915 µs 与 19.9730 µs。gem5 进程的宿主仿真耗时另有记录。[有效配置](../../configs/ARCHITECTURES.json) · [gem5 原始数据](../../raw/P4/align_walker_layernorm_xeon_proxy) · [参考计时与对齐](../../derived/gem5_reference.json)

Xeon 结果是 101 批原始墙钟的中位数。按每次计算，5% 至 95% 分位区间为 2.121–2.136 µs。空计时中位数为 2.294 µs／批，占原始时延的 13.50%。原始值为预先约定的主要读数。扣除空计时后，Concorde 与 gem5 相对 Xeon 的时延差分别为 **+25.82%** 和 **+35.90%**。这一估计量用于检查计时开销的影响。实机与仿真的差异也包含频率及微架构差异。[Xeon 全部 101 组计时](../../raw/P4/native_intervals.csv) · [Xeon 环境与计时摘要](../../derived/xeon_reference.json)

## 误差定位与下一轮最小任务

该区段为暖缓存重复执行。gem5 统计到 1 次 L1D 需求缺失，重命名阶段因写队列满而受阻的计数为 17,518。模型的结构下界为 17,863 周期。有限队列、按序提交与写出约束增加 19,120 周期，取指反事实差值 \(R-H\) 为 0。下一轮可对照写队列分配、写出响应和回收时点。现有计数和周期使用不同单位，实际的 2,963 周期误差仍需用干预定位。此区段相对 gem5 的 7.42% 高于此前的 5% 参考线。[分解与原始计数](../../derived/THREE_WAY_COMPARISON.json) · [完整资源分解](../../derived/concorde_components.json.gz)

下一轮优先在这组相同输入上验证写队列回收模型并降低 Xeon 计时边界开销。随后扩大到一个真实复用步的 CPU 区段。项目最终需要能比较芯粒候选之间的 CPU＋NPU 执行与搬运差异，此处覆盖其中一个实际算子的 CPU 时延。

## 执行记录与预算

- 一次成功的原 CPU 控制器步复放，两份测量批长不同的预热测试 ELF。24 次循环的采集在原记录上限停止并归档。三方比较使用缩短到 8 次的唯一合格 ELF。[初始预算](../../configs/BUDGET_LOCK.json) · [缩短区段与第一份归档](../../configs/SHORTER_REGION_LOCK.json)
- 顺序 gem5 两次进程启动因缺少脚本或探针路径退出，客体执行均为 0，该队列关闭。后续单独冻结的离线解码执行了 0 条仿真指令。离线工具编译和初始化配置失败也留有记录，修正后取得完整输入。正式 O3 详细仿真执行 1 次且对齐通过，Xeon 正式计时进程执行 1 次。[离线预算](../../configs/OFFLINE_DECODE_LOCK.json) · [命令和所有失败](../../commands.log) · [实耗](../../derived/BUDGET_USED.json)
- 25 项顶层科学命令合计 103.26 秒，含诊断、功能捕获和验证。累计宿主 CPU 约 91.13 秒，嵌套进程只计入上层一次。工作区缺少可读取的 Git HEAD 和 dirty patch，代码、配置、输入和结果以 SHA-256 记录。[成本账](../../cost_ledger.csv) · [环境与 Git](../../environment/host.json) · [阶段状态](phase_status.json)
- 在本次运行目录执行下列只读命令，可验证留存文件、封存时序、原始参考及三项耗时。[复算脚本](../../tools/verify_saved.py)

~~~bash
python3 -B tools/verify_saved.py
~~~

