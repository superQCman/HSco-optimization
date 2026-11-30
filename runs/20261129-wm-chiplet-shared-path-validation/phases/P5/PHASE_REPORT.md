# P5 · 真实双 Tile 共享 DMA 与 SRAM 路径

用种子 106 的真实尾块和自然重规划 GEMM，对比机制解析和可逐拍观察的 RTL 路径。用公开 verilog-axi 的 DMA 和 RAM，加一个单描述符所有权仲裁器。每 Tile 的局部 SRAM 参考用 4 个独立 bank，每 32 B 交错放置。匹配原映射的计算与 DMA 分相方式，两个 Tile 共享一个 DMA。同一 Tile 内同时计算和搬运时的 bank 冲突，以及目标 SRAM 宏、D2D、跨时钟域和 PPA 仍待验证。 [封存真实数据与预测](../../configs/NPU_PREDICTION_SEAL.json) · [仲裁 RTL](../../rtl/shared_owner.sv)

| 真实算子与映射 | 描述符 | RTL 周期 | 预测周期 | 累计等待周期 |
|---|---:|---:|---:|---:|
| 尾块，两档相同分块 | 4 | 1,074 | 1,074 | 606 |
| 重规划 480 KiB | 64 | 446,142 | 446,142 | 59,399 |
| 重规划 640 KiB | 32 | 362,102 | 362,102 | 18,806 |

100 个描述符的就绪、接受、完成和累计等待逐一核对，真实输入与输出搬运共 23,365,824 B。数据和总线字节、LAST、标签回执与 burst 全部对齐。算子的阻塞计算边界采用已经取得的匹配阵列参考周期开销。验证明确了状态回执后下一拍才允许重新占用 DMA，因此通过范围内将一拍资源释放规则接回事件模型。 [逐描述符数据](../../derived/NPU_SHARED_EVENTS.csv) · [RTL 准入](../../derived/NPU_SHARED_ADMISSION.json)

首个构建触发 Icarus 的内部表达式宽度断言。随后将 SRAM 索引等价改写，并统一继承的 AXI 地址位宽到封存的 24 位暂存规则。原预测和刺激哈希继续封存，三个计时样本均在修复后运行。实际 RTL 构建 3／4 次，逐周期执行 3／6 次。 [首次构建日志](../../raw/P5/build_shared_rtl.log) · [兼容性变更](../../derived/RTL_SYNTAX_COMPAT.diff) · [实际 RTL 可追溯版本](../../derived/RTL_ROUTE_BINARY.json)
