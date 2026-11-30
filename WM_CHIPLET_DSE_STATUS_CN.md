# 动态 World Model 芯粒项目进度与后续验收

2026-11-29（北京时间）

**最新 P4 CPU：已修复采样与相同分数的 `topk`，但整窗选动作仍未通过。** 两个真实开发种子每种 46 次采样、计数器均通过；119 相同分数输入 12/12 次 `topk` 值与索引逐位相同。用修复后的 CPU 结果真实驱动两步，第一步动作通过；第二步全部 64 个入围候选仍相同，却因候选 417/232 的微小分差翻转而选了另一动作。SQ32 已验证局部指令兼容修正和事件 65 的实际请求；无完整目标时钟，正式参考仍为 0/10。写队列探针的新采集器通过离线核验，但 SQ23 启动受内置 Python 3.8 兼容性阻塞，无新三档比较。[连续两步、模块成绩和下一项诊断](runs/20261129-walker-cpu-window-parity/REPORT_CN.md)

**Walker 151 的 CPU 验证已按要求暂停。** 66 个真实区段、6 档写队列共封存 396 个预测，当前经独立时钟和输出核对 258 个。融合 MAPE 0.6125%，排序 359/381。按算子简单规则在全部 198 个未标定容量预测上与融合同值。22 个新增归一化区段的 16／24 项全被判成同速，实测 24 项快 1.509%–1.673%。完整六档误差及十倍效率尚待验收。[本轮收尾报告](runs/20261129-wm-chiplet-cpu-fusion-row-state/closeout/PHASE_REPORT.md) · [四页消融图](runs/20261129-wm-chiplet-cpu-fusion-row-state/closeout/CPU_ABLATION_CN.pdf)

**Walker 139 的 CPU 融合模型平均误差为 0.5995%，判对 436/440 对区段排序和 10/10 对累计排序。** 两个短归一化区段一共有四对同速误报。相同双核且含准备与标定的实测墙钟比为 11.79 倍，等质量十倍目标仍开放。同标定预算的按算子简单规则在 132 个未标定点上与完整融合逐点一致。种子 119 的 32 步 Walker 功能配对及两档物理回放已完成，P5 的双 Tile 局部 RTL 已验证 DMA 释放规则。目标芯粒绝对时延、PPA 和三负载联合选型仍待验证。[Walker 139 完整验收报告](runs/20261129-wm-chiplet-cpu-fusion-queue-boundary/phases/P4/PHASE_REPORT.md) · [P5 局部 RTL](runs/20261129-wm-chiplet-shared-path-validation/phases/P5/PHASE_REPORT.md) · [整体计划](WM_CHIPLET_DSE_PLAN_CN.md)

**P4 CPU 连续窗口开发验收已执行，正式盲测未准入。** Walker 119 两步源轨迹完全复现，3,730 个事件已对账。SQ32 原生／gem5 连续客体只通过事件 0–34，6,158,703 周期分项对齐，尚无完整目标 CPU 步。同一两步的 3,362 次原生逐调用对照中，46 次采样与 1 次 `topk` 的结果不匹配；不能绕过它们回填 CPU 输出。Walker 149 的 24 行开发探针在 23 项达到记录上限，24/25 项按规则未开。完整窗口误差与同质量 10× 均未测，151 仍挂起。[本轮证据](runs/20261129-walker-cpu-window-admission/REPORT_CN.md) · [验收标准](P4_CPU_WALKER_ACCEPTANCE_CN.md)

## 最终交付

为 **TD-MPC2＋AdaReP、Cosmos＋WorldCache、WorldParticle** 选一套共享的 CPU＋NPU 芯粒硬件。三者沿用各自的固定权重、算法阈值、精度和质量口径，分别选择合法的线程、分块、数据放置和执行顺序。P8 交付同一硬件配置、三套软件映射和可复现的独立验证。多精度 DSE 须同时达到**比纯解析更准**，以及**在同等已验证设计质量下比详细仿真路线和 RTL 路线都更快**。

## P0–P3 已有基础

| 阶段 | 完成了什么 | 还需补什么 |
|---|---|---|
| **P0 资产与后端审计** | 已盘点三个真实负载的代码、权重、数据、工具和历史证据，并记录可验证、待验证、缺失和阻塞。 | 作者制品缺口、目标硬件和工艺库仍按证据状态登记。工作区 Git 基线不可读，当前以输入与源码指纹追溯。 |
| **P1 冻结设计与质量** | 定义了首个 Walker 开发窗口、共同 FP32 功能口径、算子支持和两档合法映射。每 Tile SRAM 为 480／640 KiB，配置与映射有哈希。 | 新开放的 CPU 核数、Tile 数、D2D 等变量要证明配置变化怎样进入执行机制、怎样改变事件或成本。另两个负载分别冻结本身的质量口径及容差。 |
| **P2 真实轨迹与逻辑 IR** | Walker-walk 种子 106 和独立留出的种子 119 各有连续 32 步通过功能配对。种子 119 中有 25 步规划或重规划、7 步自然复用。IR 保存算子、分支、依赖和对象版本。 | 另两个负载的连续 IR 和功能配对在 P7 补齐。 |
| **P3 候选物理展开** | 同一条真实轨迹已经展开为计算、搬运、依赖与资源事件。两档有效 MAC 相同。640 KiB 合并分块，GEMM 块数从 125,130 降至 63,882，D2D 有效负载从 52.639 GB 降至 36.727 GB。 | 在 P4／P5 取得更多服务与争用证据后，用同一事件接口复算完整时延。容量变化在这里影响物理分块，逻辑复用沿用原分支。 |

[P0 首次审计](runs/20261126-wm-chiplet-p0-p3/FIRST_DELIVERY.md) · [P2／P3 功能和事件配对](runs/20261127-wm-chiplet-p3-replay/NEXT_ROUND_REPORT.md) · [变量证据](runs/20261127-wm-chiplet-p3-replay/VARIABLE_EFFECTS.csv) · [算子支持](runs/20261127-wm-chiplet-p3-replay/OPERATOR_SUPPORT.csv)

## P4 当前进展与验收

**新真实几何和同标定预算消融封存。** Walker 151 已冻结 66 个真实区段、六档容量的完整预测，独立直接仿真已挂起，4／8 项完整，16／24 项各核对 63 段，32／48 项尚未启动。Walker 149 的四种行数对照已把原来三行的 205.59 周期多估分解为容量插值 133.59 和按行放大 72。按算子简单规则在三档未标定容量的 198 个预测上与完整融合同值。[配对实测](runs/20261129-wm-chiplet-cpu-fusion-row-state/derived/ROW_FACTORIAL.json) · [封存消融](runs/20261129-wm-chiplet-cpu-fusion-row-state/derived/SEALED_ABLATION_CN.md)

**Walker 139 的解析消融。** 开发种子 106 的 18 个详细参考供各个同预算方法使用。对归一化采用容量倒数插值、对乘法取较高档的简单规则，总体误差为 0.5985%，与完整融合的 440 个区段配对判断全部相同。完整融合额外耗时 183.57 秒。针对启动栈布局的配对中，一次性入口项可以区分同速和跨行写带来的加速。139 与 137 的 44 个区段第一输入张量都变了，220 个 gem5 周期却完全相同。新的泛化证据需要包含确有改变的目标指令或地址行为。[六页消融图](runs/20261129-wm-chiplet-cpu-fusion-queue-boundary/derived/CPU_ABLATION_CN.pdf) · [独立复算](runs/20261129-wm-chiplet-cpu-fusion-queue-boundary/derived/AUDIT.json) · [全成本](runs/20261129-wm-chiplet-cpu-fusion-queue-boundary/derived/COSTS.json)

**Walker 137 的两点标定对照。** 8、16、48 项写队列均未参与标定。只用两档 gem5 标定点插值的留出误差为 1.80%，判对 112/132 对。完整融合误差为 3.33%，判对 130/132 对，多判对的 18 对全部来自完整广播乘法。相同预算的简单插值在完整 LayerNorm 上给出了更低的平均误差。跨容量复用把解析和预测由 42.69 秒降到 9.39 秒，220 点逐值相同。[消融图表](runs/20261129-wm-chiplet-cpu-fusion-efficiency/derived/CPU_ABLATION_CN.pdf) · [分项成本](runs/20261129-wm-chiplet-cpu-fusion-efficiency/derived/COSTS.json)

| 工作线 | 已经完成 | 下一项验收及原因 |
|---|---|---|
| **CPU 解析与详细仿真** | 此前纯解析在 16 个公开基准点上 MAPE 为 **3.62%**。Walker 119 的 12 个短区段配置由纯解析 **28.45%** 降到融合 **1.10%**。Walker 137 的 220 点由 **21.14%** 降到 **2.04%**。Walker 139 的同规模全域参考给出 **0.5995%** 和 **436/440**，累计排序 **10/10**。真实乘法的两种入口布局均判对。 | 先在同一真实输入的 2、3、4 行上区分容量插值误差与逐行缩放误差。再用具有不同访存或写入突发的独立窗口检验物理模型相对简单规则的净增量。[短区段误差分解](runs/20261129-wm-chiplet-cpu-fusion-queue-boundary/derived/SHORT_LN_TRANSFER.json) |
| **NPU 解析与共享路径 RTL** | Sparseloop／Timeloop 五组 140 个用例已复算。局部 FP32 阵列核对通过。三个真实双 Tile 用例的 100 个 DMA 描述符逐周期及逐字节对齐，一拍 DMA 释放规则已接回事件评价。 | 核对共享仲裁与目标 SRAM 实际端口、D2D 回执及可实现频率，补足更广范围的真实共享资源证据。 |
| **DDR 和整窗条件排序** | Ramulator2 已核对两种 DDR 地址映射。在独立的 Walker 119 窗口，MOP4CLXOR 组件参考给出 480／640 KiB 的 NPU 路径 **5.312／3.893 s**，差 **1.419 s**。 | 补齐 CPU 与 D2D 等实际绝对时序。重新核对可比较的整机绝对误差、排序和更广的设计变量。 |

通用 CPU 核以 gem5 为详细参考。局部 RTL 覆盖已封存的共享 DMA 与私有 SRAM 参考，整窗排序仍使用共同 CPU 代理和已声明的 D2D 时序。Concorde 作者原件、Sparseloop Fig.12 L07 与 SCNN 独立参考的缺口已有记录。 [Concorde 修改与适用范围](runs/20261128-wm-chiplet-p4-concorde-continuous-supply/MODEL_CHANGES_AND_RESULTS.md) · [真实 CPU 留出](runs/20261129-wm-chiplet-shared-path-validation/derived/CPU_HOLDOUT_ADMISSION.json) · [新整窗条件排序](runs/20261129-wm-chiplet-shared-path-validation/derived/WALKER119_COMPARISON.json) · [作者制品缺口](runs/20261129-wm-chiplet-joint-calibration/derived/AUTHOR_ARTIFACT_GAPS.json)

## P5–P9 按阶段交付

| 阶段 | 当前基础 | 还要做什么以及何时算完成 |
|---|---|---|
| **P5 关键 RTL 与 PPA** | 局部阵列和 DMA 已有逐拍参考，双 Tile 共享 DMA 的真实测试通过。 | 对目标 SRAM 端口、D2D 接口和相关自定义模块配对逐拍行为。审计并锁定工艺库、时序约束、SRAM 宏和接口模型。交付可追溯的功能、背压周期、可实现频率、面积、功耗与能耗。 |
| **P6 TD-MPC2 有限空间选型** | 两档 SRAM 的工作量和条件排序已知。 | 从 A/B 起冻结小候选域、完整控制质量和新场景，为域内候选取得独立高精度参考。在同一预算下比较枚举、随机和局部搜索，报告排序、可行性、选择损失以及全成本。包含完整 PPA 约束的判定依赖 P5。 |
| **P7 三个负载共享硬件** | WorldParticle 有原生 H100 历史轨迹和自然邻接变化。Cosmos 官方单体已有验证视频，WorldCache 路径的真实配对仍卡在资产、运行环境和质量验证。 | WorldParticle 将邻域、索引、汇聚及 Attention／GEMM 接入同一 IR 与评价器，验证动态性是否影响整窗。Cosmos＋WorldCache 用合法本地资产完成同种子启用／禁用配对，记录实际去噪、缓存命中和对象版本。交付同一硬件哈希下三套合法映射、分负载质量和可核验的资源需求。 |
| **P8 多精度 DSE 与最终验证** | 已有解析预测、详细仿真和局部 RTL 的配对结果。 | 用解析模型快速筛选，详细仿真复核入围、排序接近和超出支持域的配置，RTL／PPA 核对关键约束。按下面的精度和效率对照验收，交付共享芯粒方案和复现包。 |
| **P9 可选时序反馈** | 当前 Walker 结果使用经过功能配对的固定逻辑轨迹。 | 存在真实反馈路径时，从同一初始状态配对验证芯粒耗时是否改变后续控制状态、分支或环境演化，再据此重新生成后续工作。 |

[验收矩阵](runs/20261127-wm-chiplet-p3-replay/configs/task_pack/tests/ACCEPTANCE_TEST_MATRIX.md) · [WorldParticle 原生历史实验](wm_h100_phase0/l3_worldparticle_v1/L3_REPORT.md) · [Cosmos 单体功能记录](wm_h100_phase0/runs/bmk-l2-cosmos-worldcache/smoke-cosmos-nvidia-offline/smoke_validation.json) · [WorldCache 准入状态](wm_h100_phase0/analysis/bmk-l2-cosmos-worldcache/gate.json)

## 执行顺序与最终标准

**下一轮**先以真实归一化行数和写队列容量做配对，分别测相邻档插值与按行迁移的误差。新 Walker 窗口先核对访存、算子形状或写入突发改变，再冻结全域参考及同预算强对照。NPU 补目标端口、D2D 与频率条件。种子 119 整窗记录供后续整机接入时核对。P7 的资产和真实轨迹准备可并行推进。新队列先冻结样例、配置、次数、存储和通过条件。[短 LayerNorm 配对诊断](runs/20261129-wm-chiplet-cpu-fusion-efficiency/derived/SHORT_LN_DIAGNOSIS.json) · [完整 LayerNorm 配对诊断](runs/20261129-wm-chiplet-cpu-fusion-efficiency/derived/FULL_LN_DIAGNOSIS.json)

- **精度验收。** 用同一批封存场景、候选和独立参考对照纯解析。多精度方法的端到端平均误差 MAPE 必须更低，同时各 WM 满足 **MAPE ≤10%、P95 APE ≤20%**，有限参考域内的**选择损失 ≤5%**。
- **效率验收。** 按相同的功能、选型质量和 PPA 约束，分别比较达到验收门槛的总耗时。多精度路线须同时比详细仿真路线和 RTL 路线更短。总耗时计入采集、构建、标定、仿真、RTL／综合、搜索及最终回验。整机 RTL 路线需有同范围参考，已有局部 RTL 用于对应部件对照。

每次汇报要给出完成了什么、为什么做、下一步通过条件，以及它为共享芯粒方案补了哪条证据。 [最终实验口径](WM_CHIPLET_DSE_PLAN_CN.md) · [已有图表](runs/20261128-wm-chiplet-evidence-atlas/wm-chiplet-results.pdf) · [最新联合标定图表](runs/20261129-wm-chiplet-joint-calibration/derived/JOINT_CALIBRATION_CN.pdf)
