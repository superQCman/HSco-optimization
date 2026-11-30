# TD-MPC2＋AdaReP P3 复验

**本轮 P2、P3 通过。** 一个真实 32 步窗口完成了功能配对、逻辑 IR 和两档 SRAM 的模型评价。最小闭环使用共同的 FP32 参考，目标时延字段已填入未标定的解析事件估计。

## 范围与能力

Walker-walk、seed 106、原作者权重、AdaReP 参数、FP32 和比较容差均沿用上一轮。时间窗由 16 步延长为预先冻结的 32 步，覆盖重置后的观测 0 至动作 31。A 的分块规则固定共同的算术子块，每个输出使用完整 K。B 在 640 KiB 物理块内组合相同的算术子块。目标为单 CPU chiplet 和一个双 Tile NPU chiplet，计时边界排除 MuJoCo 执行与模型加载。

目标 CPU/NPU 指令与详细时序后端、物理 D2D/DRAM、RTL 和综合沿用上一轮的缺项。Cosmos＋WorldCache 与 WorldParticle 仍为资产审计范围。工作区 Git commit 和 dirty patch 仍无法取得，实际源文件、配置和权重指纹已复验。[能力清单](CAPABILITY_MATRIX.csv) · [变量与机制](VARIABLE_EFFECTS.csv) · [算子支持](OPERATOR_SUPPORT.csv) · [冻结配置](configs/TD_SCENARIO.json)

## 真实动态性与功能闭环

32 步中有 1 次初始规划、18 次偏差重规划、3 次计划耗尽重规划、10 次自然复用。非有限触发未观察到。41,063 次 ATen 调用及状态依赖形成同一逻辑 IR。两个候选各通过 3,760 个 GEMM 的既定 FP32 容差比较。三条闭环的动作、观测、回报、分支、计划游标、随机数和控制器状态逐步匹配。[功能对照](raw/P2/td_capture/equivalence.json) · [轨迹证据](workloads/tdmpc2_adarep/DYNAMICITY_EVIDENCE.md)

## 两档物理事件结果

| 同一轨迹与软件模板 | A | B |
|---|---:|---:|
| 每 Tile SRAM | 480 KiB | 640 KiB |
| 每 Tile 峰值驻留 | 431,104 B | 596,480 B |
| 物理 GEMM 块数 | 125,130 | 63,882 |
| 有效 FP32 MAC | 510,740,666,368 | 510,740,666,368 |
| D2D 有效负载 | 52,639,210,656 B | 36,726,593,760 B |
| D2D 线传字节 | 52,647,268,608 B | 36,730,712,832 B |
| 目标动作末尾 tick | 411,047,122,496 | 367,228,815,920 |
| 目标模型时延 `uncalibrated` | 11.417975625 s | 10.200800442 s |
| 事件行数 | 1,426,317 | 813,837 |

时基为 36,000,000,000 ticks/s。B 减少 15,912,616,896 B D2D 负载，B−A 为 -1.217175183 s（-10.66%）。在本窗口的十个复用步，两档逐步模型时延相同，首次复用步均为 57.677694 µs。时延差出现在规划路径。两个候选均为 `approximate / uncalibrated`，独立后端标定、完整控制质量、PPA 和选型验证尚无本轮证据。

- 共同轨迹 SHA-256 为 `a05da43f2c4de2fbb0835f1f50840fb367c3bb842827775e86c94b1206c5c8a6`。
- A 生效配置 SHA-256 为 `ee336e7633f114333c3dc67945151d04ccdfaec3dc91be437619f242525cb10d`，B 为 `8134deb7288dc105398f6ec1488bfa3b3812b9c1f3a30ac1a92a933ed055504d`。

[复算对照](derived/PAIR_COMPARISON.json) · [A 事件](derived/candidate_A/physical_events.jsonl.gz) · [B 事件](derived/candidate_B/physical_events.jsonl.gz)

## 验收、预算与复现

8 项机制单测通过。独立复核扫描 2,240,154 条事件，核对前驱、存储版本、Tile 容量、MAC、协议流量、精确时钟及末动作。一个真实场景、三次配对执行、两个候选，单卡容器占用 80.737 s（0.02243 GPU·h）。容器 Python 进程测得 78.444 核秒，设备全局峰值显存未知。详细仿真、RTL、综合均为 0 次。

[实际命令](commands.log) · [预算](derived/BUDGET_USED.json) · [验收表](ACCEPTANCE_RESULTS.csv) · [复现](REPRODUCE.md) · [证据索引](EVIDENCE_INDEX.csv)

下一阶段最小目标是冻结 P4 预算并取得可独立验证的 CPU/GEMM、搬移与存储局部时序样本，先校准事件服务参数。
