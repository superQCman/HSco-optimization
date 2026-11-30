# 首轮 P0–P3 交付

## 实际完成与未完成

真实完成资产审计、范围与预算冻结、16 步 TD-MPC2＋AdaReP 源采集、逻辑 IR、两个候选的条件性物理执行、功能与事件验收。各阶段为 `partial`。最小闭环质量门失败，两个候选的有效目标时延均为空。目标后端标定、PPA、完整控制质量、DSE 选型与独立复核尚未完成。

## 能力审计

| 能力 | 状态 | 实际验证 |
|---|---|---|
| 现成目标 CPU / NPU 后端 | missing | 工作区与工具入口均未找到 |
| 现成 NoC/D2D/DRAM 与反馈 | missing | 新增的地址无关事件机制有守恒证据 |
| TD-MPC2＋AdaReP | verified | 真实 rollout、采集配对、实际重规划与复用 |
| Cosmos＋WorldCache | present_unverified | 本地权重、提交与旧 Cosmos baseline 已查，缺同版本 WorldCache 复用原始记录 |
| WorldParticle | present_unverified | fancy_fluid 作者代码、权重、NPZ 和原始历史 CSR 已查，本轮未运行 |
| RTL / 综合库 | missing | 工具、关键 RTL 与库未发现 |

[完整能力表](CAPABILITY_MATRIX.csv) · [环境审计](ENVIRONMENT_AUDIT.md) · [历史原证据](EXISTING_EVIDENCE_INDEX.csv)

## 两个候选的最小配对

`uncalibrated`，使用同一 16 步逻辑轨迹、固定 FP32 和一个软件模板。逻辑轨迹 SHA-256 为 `69df6d8def96d3766bc610d29e604ac6e17090257d0ef197681f5178eff4c444`。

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

[复算明细](P3_TD_MINIMAL_LOOP.md) · [机器可读差异](derived/PAIR_COMPARISON.json) · [软件与硬件变量](VARIABLE_EFFECTS.csv) · [算子支持](OPERATOR_SUPPORT.csv)

## 动态性与风险

初次规划 1 次，偏差重规划 14 次，复用 1 次。计划耗尽、非有限触发未观察。采集配对精确一致。候选每个 GEMM 达到容差，闭环分支在两个步发生偏离，两个候选共同的功能轨迹不能沿用原始 eager trace 作有效时延评分。未校准的条件性结果可用于核对机制。完整 500 步回报、PPA、误差与选型可靠性仍无本轮证据。详见 [动态性](workloads/tdmpc2_adarep/DYNAMICITY_EVIDENCE.md) 与 [采集开销](workloads/tdmpc2_adarep/PROFILE_OVERHEAD.md)。

## 命令、证据与成本

本地根目录没有 Git 元数据。上游 TD-MPC2 声明版本为 `332f19e4aba4bffe2dc736f45ea7f7bdc585903a`，实际源码、补丁、权重与环境由字节 SHA-256 和镜像 ID 固定。1 个真实场景，2 个硬件配置，0 次详细架构仿真、RTL、综合。3 次单卡容器共 54.315 s（0.01509 GPU·h）。单卡占用时段与宿主计量分列，容器 CPU 与 GPU 峰值未测。

[命令](commands.log) · [预算](derived/BUDGET_USED.json) · [成本流水](cost_ledger.csv) · [验收表](ACCEPTANCE_RESULTS.csv) · [复现](REPRODUCE.md) · [证据索引](EVIDENCE_INDEX.csv)

## 下一轮最小目标

先冻结新预算，用 A/B 已呈一致的分块 FP32 功能语义重新采一条配对真实轨迹。验证原生动作、分支和观测跨 A/B 保持一致，自然分支照实保留。通过后重算有资格的两档目标事件，再开启局部校准。
