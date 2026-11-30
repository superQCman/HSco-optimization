# P3 参数出处

所有模型时间参数均为 `uncalibrated`。周期频率与带宽用于测试机制。精确数值见 [生效配置](event_profiles.json)。

| 参数／机制 | 单位与规则 | 出处／限制 |
|---|---|---|
| CPU 频率、派发与元数据 | Hz、cycles。CPU 派发 40，元数据 8，内核启动 24 | assumed_unvalidated。单 x86-64 lane，无目标指令/CPI 或 cache 模型 |
| CPU ATen 内核 | 分类工作量×每单位有效周期外加启动。归约、特殊函数、采样分别赋值 | assumed_unvalidated。见 model_snapshot/cpu_cost.py，搜索或采样内部实现尚未标定 |
| NPU | 16×16 输出驻留阵列。每 M/N wave 为 K＋行＋列−2 个周期，偏置另加输出处理周期 | 支持域为声明的 FP32 GEMM 形态。计数公式是结构假设，实际时序未验证 |
| SRAM | 4(MK＋KN＋MN)，有偏置再加 4N，按实形尾块 | derived。独占一个输出块，每 Tile 独立。地址、bank、port 未建模 |
| DMA | setup＋ceil(bytes / rate)，单服务点 | assumed_unvalidated |
| D2D | setup＋ceil((header＋对齐字节)/rate)，半双工 FIFO | assumed_unvalidated。32 B 头与 32 B 补齐是建模设定，PHY 与 credit 未建模 |
| DRAM | setup＋ceil(bytes / rate)，CPU chiplet 的地址无关单服务点 | assumed_unvalidated。无行命中、bank 定位或实际控制器参数 |
| 资源争用 | 就绪后 FIFO，资源槽占用至服务结束，计算等待回执 | 事件队列机制与独立本地守恒检查 |
| 评价器 | 单主机 Python 进程，宿主墙钟和 CPU 时间单列 | 两张候选表的计时和 GPU profiler 无关 |

ATen 回放中的 CUDA 数值是功能参考。参数校准、RTL 与能耗未知。CPU 内核计算周期与显式 DRAM 服务分属不同事件。
