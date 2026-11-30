# P3 最小目标事件回放

两档在声明的结构和容量内均可展开。统一输入逻辑轨迹哈希为 `69df6d8def96d3766bc610d29e604ac6e17090257d0ef197681f5178eff4c444`，逻辑 IR 文件哈希为 `a406befc8560c39231124f986516994d83edc684a7f449cf18ec2d1a0ed4eae8`。软件模板、权重、精度和 16 步控制窗口一致。所有时间解算使用 36,000,000,000 ticks/s。

| 项目 | 候选 A | 候选 B |
|---|---:|---:|
| 每 Tile SRAM 配置 | 480 KiB | 640 KiB |
| 单 Tile 峰值驻留 | 431,104 B | 596,480 B |
| 有效配置哈希 | `d704c9502690e6cd120f9daee9c8094d133de864db4d03e907b0dbff7e77f944` | `97f67a22f68c114e5ccce7f1265c87219fb8bf9001f06debedfaba1cb25036dc` |
| GEMM 输出块数 | 85,281 | 43,521 |
| 有效 FP32 MAC | 348,231,474,176 | 348,231,474,176 |
| D2D 有效负载 | 35,887,116,816 B | 25,037,605,296 B |
| D2D 线传字节 | 35,892,608,640 B | 25,040,411,520 B |
| 事件完成时刻 | 280,247,284,570 ticks | 250,371,166,450 ticks |
| 未标定的条件性窗口时延 | 7.784646794 s | 6.954754624 s |
| 通过质量门的目标时延 | null | null |

B 少 41,760 个块，D2D 有效负载少 10,849,511,520 B。对逻辑 op 204 的真实 512×512×512 带偏置 GEMM，M×N 的子块由 64×128 改为 128×128。两者均为 134,217,728 MAC，32→16 个块，D2D 负载 13,647,872→9,445,376 B。容量影响可追至配置读取、分块、逐块重复权重和 DMA/D2D 服务。两档最终 DRAM 语义存储峰值相同，812,562,172 B，释放按采集到的作用域边界保守处理。

事件复核逐行读取两份原始压缩 JSONL，累计 A 971,478、B 553,878 行。检查内容包括前驱就绪、数据版本、Tile 容量与释放、二维分块覆盖、通信协议字节、资源竞争、时钟与动作完成。D2D 队列的服务结束事件约束后续 DMA 和计算。定向合成套件 7 项通过。指标由最终动作时间得到，队列合计独立记录。

每个候选各比较 2,720 个实际分块 GEMM，均满足预设容差。闭环动作在第 3 步超容差，14–15 步的分支或游标不一致。A 和 B 的分块功能序列逐步相同，均没有观测到复用。原始 eager 轨迹在第 14 步有自然复用。两组结果的 `functional=infeasible`、`result_status=invalid`，`target_latency_s=null`。上表仅计算固定原轨迹的条件性机制差异，B−A 为 -0.829892170 s（-10.66%）。CPU、NPU、DMA、D2D、DRAM 服务参数未标定，面积、能量、功耗与 PPA 可行性未知。

[候选 A 评价](derived/candidate_A/evaluation_result.json) · [候选 B 评价](derived/candidate_B/evaluation_result.json) · [原始 A 事件](derived/candidate_A/physical_events.jsonl.gz) · [原始 B 事件](derived/candidate_B/physical_events.jsonl.gz) · [复算](derived/PAIR_COMPARISON.json) · [闭环数值证据](raw/P3/tiled_reference/equivalence.json)
