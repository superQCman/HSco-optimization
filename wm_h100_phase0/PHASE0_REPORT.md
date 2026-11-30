# WM Benchmark H100 Phase 0 部署与准入报告

## 准入结论

**Walker-walk 单任务通过 G1–G3，可作为后续 DSE 的候选负载。** 在 10 个独立初始 seed 上，AdaReP 的完整闭环耗时减少 **42.07%**，95% CI 为 **[41.16%, 42.75%]**。归一化平均回报变化 **−0.32 个百分点**，95% CI 为 **[−0.43, −0.21]**，在冻结的 5 点质量门槛内。完整 L1 三任务组合未达到同一质量要求。新补充的时间线将 Walker 的配额减速定位到主机提交和 GPU kernel 之间的等待。L3 优先保留 SceneStreamer 的跨场景算子规模变化，WorldParticle 保留为固定粒子规模的邻接对照。两项 L3 均处于有限预筛，L2 待权重准备，目标 Chiplet 的选型价值有待验证。[机器可读准入表](BENCHMARK_DECISION.csv)

| 候选 | 部署与证据 | 本轮处理 |
| --- | --- | --- |
| L1 TD-MPC2 + AdaReP | 3 项真实任务、270 次正式 T0、90 次轻量回放。Walker 单任务通过 G1–G3，物理 HBM 证据限匹配动作。 | Walker 达到 `ready_for_DSE`。Cheetah 与 Finger 暂不纳入冻结配置下的核心负载。 |
| L2 Cosmos + WorldCache | 官方模型和安全组件许可已验证。等待用户在其他机器准备权重，尚无验证通过的视频。 | 已准备配对烟测和六场景 pilot 输入。正式质量评分等资源就绪。 |
| L3 SceneStreamer | 官方 full-large 权重通过 H100 烟测，完成六个作者示例的有限 pilot。相同 Motion 步的两个自然场景间观察到 **7.69×** GPU kernel 忙时和 **53.28×** HBM 流量。 | 优先保留跨场景 L3 候选。主动生成及退出和独立验证待建立。 |
| L3 WorldParticle | 官方 fancy_fluid 权重在 H100 原生 FlashAttention 通过烟测，三个作者验证场景各测三个自然窗口。 | 保留为同粒子数量、不同邻接的对照。 |
| L3 SMART / ProSim | SMART 无可验证的作者权重。ProSim 完成烟测与 12 个作者示例 pilot。 | 保存历史证据，现行 L3 以两项新候选的预筛为准。 |

## 平台与试验范围

LOCAL-HOST 选用单张空闲 H100 PCIe，设备 UUID 以 `efc78b27` 起始，显存 81,559 MiB。GPU0 在预检时已有任务，同一张完整 GPU 作为本轮基准。执行时保持共享驱动、MIG、时钟和功率配置。FP32 累加 BF16 GEMM 实测中位服务能力约 549.61 TFLOP/s，流式 triad 的逻辑吞吐约 1.736 TB/s。NCU 的两个 DRAM 读写指标均通过微基准核验。GPU 占用和运行间隔以每次执行前后的记录及 `budget.csv` 为准。[预检](platform/preflight.json) · [微基准标定](platform/calibration_summary.json) · [GPU 预算](budget.csv)

原始试验包、协议、采集契约及摘要位于 `specification/`。L1 使用独立种子做 pilot 并在正式试验前冻结。L2 与 L3 在该次冻结时还未列入正式样本矩阵。其后新增的许可与示例执行证据随各自部署清单记录。[冻结协议](protocol_frozen.json)

## L1 正式证据

每项任务使用作者 5M 模型和单任务权重。三种方法均执行完整 500 步，归一化回报为原始回报除以 1000。每个 seed 的三次 T0 测量先取中位数，再按 seed 做成对 bootstrap。每项任务有 10 个独立 seed，表中区间为 95% CI。动力学计数包含 AdaReP 对缓存轨迹的额外预测。[TD-MPC2 权重](https://huggingface.co/nicklashansen/tdmpc2/tree/8fb2a82efb3bae96941da440128fe1332e4394fd) · [AdaReP 方法](https://arxiv.org/html/2606.23079#S4.SS2) · [原始分析](analysis/bmk-l1-tdmpc2-adarep/formal/summary.json)

| 任务 | 完整回合耗时减少 | 归一化回报变化，百分点 | 动力学调用减少 | 提前重规划 / 适用步 |
| --- | ---: | ---: | ---: | ---: |
| Walker-walk | 42.07% [41.16%, 42.75%] | −0.32 [−0.43, −0.21] | 54.35% | 607 / 3,622，16.76% |
| Cheetah-run | 45.16% [43.84%, 46.36%] | −5.19 [−6.68, −3.76] | 54.67% | 555 / 3,584，15.49% |
| Finger-spin | 32.95% [31.92%, 34.02%] | −7.53 [−8.97, −5.99] | 40.89% | 1,504 / 3,934，38.23% |

固定 AdaReP 策略下，三个任务的每个 seed 都出现了实际复用和偏差触发的重规划。同一逻辑步及游标跨种子可出现不同路径。环节条件仅依赖观测、预测状态、计划和固定规则。同机重跑的 90 组 T0 与轻量轨迹动作、回报摘要完全一致。正式数据的新增编译图为零。两个调用数相同但时序不同的自然 Walker 窗口是 seed 103、109 的前 50 步，均调用 19 次规划器，控制器墙钟分别为 125.78 ms、122.17 ms。此类自然匹配保留了闭环中的状态差异，时序的独立因果效应仍未隔离。[硬件依赖审计](analysis/bmk-l1-tdmpc2-adarep/g1_independence.md) · [等调用数窗口](analysis/bmk-l1-tdmpc2-adarep/formal/g2_equal_replan_schedule_windows.csv)

Walker 的同回合、同 50 步窗口及游标控制区间中，复用的轻量控制器墙钟减少 90.03%，95% CI 为 [89.94%, 90.13%]。原逐步基线的控制器占完整回合墙钟的中位数约 85.74%。两个冻结训练 seed 各测两次的匹配动作范围内，重规划读、写中位数为 137.12/168.38 MB，复用为 0.78/0.53 MB。读写合计的中位数为 305.51/1.29 MB。指标来自 NCU 应用范围重放，且轨迹和 IR 签名与正式采集一致。样本数为两个，单次动作数据只适用于所测范围。[真机 HBM 计数](analysis/bmk-l1-tdmpc2-adarep/formal/g2_hbm.csv) · [HBM 图](figures/Fig2_L1_action_hbm.pdf)

同两组动作范围中，Nsight Systems 的重规划 GPU kernel 并集约为 4.49 ms，复用约为 0.036 ms。利用编译器生成源码核验归一化、Mish、SimNorm、线性层布局和误差监控后，模型覆盖重规划 GPU 执行时间的 92.75%–92.85%，复用覆盖 100%。两个重规划区间中，各类归一化和激活的实际向量及元素计数与解析模型一致。重规划约执行 46.78 GFLOPs、读写 1.295 GB 逻辑数据，复用约执行 0.285 MFLOPs、读写 0.591 MB 逻辑数据。对应逻辑运算强度约为 36.12 和 0.48 FLOPs/byte，用实测 HBM 读写计算则为约 153.1 和 0.21–0.22 FLOPs/byte。FLOPs 包括普通算术，特殊函数另列，剩余未建模核主要是采样、排序和归约。Walker 的匹配动作达到 G2 的质量、耗时、工作量与覆盖门槛。物理流量覆盖两个预先选定的训练 seed，样本不足以独立估计 HBM 置信区间。[匹配动作逻辑读写](analysis/bmk-l1-tdmpc2-adarep/formal/g2_extended_action_demand.csv) · [覆盖与编译源审计](analysis/bmk-l1-tdmpc2-adarep/formal/g2_extended_operator_coverage.json) · [自然控制器耗时](analysis/bmk-l1-tdmpc2-adarep/formal/g2_natural_matched.csv)

Pilot 的原阈值 1.0 让 Walker 与 Cheetah 的提前重规划率低于 10%。按预定规则把基础阈值调整一次至 0.35，用不同 pilot seed 验证，再冻结全部正式 seed。首次编译 pilot 中，首次偏差触发的调用形态冷编译占约 44.5 秒。后来独立预热所有已知规划调用形态。另一次 Cheetah pilot 的轨迹已完成，写入该次逻辑清单时因运行中更新分析代码失败。原尝试保留，完成同参复跑后才用于冻结。[Pilot 前后对比](analysis/bmk-l1-tdmpc2-adarep/pilot-adjusted/summary.json) · [部署与复现记录](deployment/bmk-l1-tdmpc2-adarep/IMPLEMENTATION.md)

Cheetah 的回报点估计超出门槛，区间跨越门槛。Finger 的整个区间均超出门槛。用 3 个新种子分别复测两任务，冻结策略在 Cheetah、Finger 分别复用 913、723 步，平均回报变化分别为 −4.95 和 −8.53 点。将阈值降到近零后，在同样的种子上全部重新规划，回报变化收窄为 +0.36 和 −0.40 点，但完整回合相对原逐步基线分别增加 12.49% 和 9.84%。诊断支持复用策略对回报损失的作用。近零阈值下的动作和逐步基线仍有差异。诊断配置与数据只用于解释回报，冻结的正式结果继续生效。[独立复用诊断](analysis/bmk-l1-tdmpc2-adarep/action_reuse_diagnostic.csv)

正式固定间隔对照在 Cheetah 的回报变化为 −7.33 点，Finger 为 −4.47 点。Finger 的区间 [−6.00, −3.11] 仍跨过 5 点门槛。[三方法的质效结果](analysis/bmk-l1-tdmpc2-adarep/formal/summary.json)

### L1 补充论证

用 10 个正式 Walker seed 的逐步记录复算 100 个 50 步窗口与 50 个 100 步窗口。逐步轻量采集与无插桩 T0 的动作和回报摘要一致。匹配条件为同一 seed、同初始游标、相同实际规划次数，以及记录覆盖范围内相同的逻辑 FLOPs 和读写量。高突发窗口比低突发窗口至少多两对相邻重规划。先在每个 seed 内汇总，再按 seed 重采样。50 步的 7 对窗口覆盖 5 个独立 seed，高突发窗口控制器耗时增加 **2.72%**，95% bootstrap 区间 **[1.27%, 4.81%]**，两侧精确符号检验 **p=0.0625**。100 步窗口的效应为 **+0.32%**，区间 **[−1.47%, 3.44%]**，覆盖 3 个 seed。两个互不复用 seed 的同位置 50 步跨种子对照中位差为 **−0.93%**。两份与原轨迹一致的正常 Nsight 记录覆盖其中 5 个同 seed 配对，GPU kernel 计数逐对相等，GPU 忙时变化为 **−0.0021% 至 +0.0271%**。自然窗口保留状态与历史的差异，现有数据无法隔离释放时序的因果效应，也未显示可稳定复现的较大效应。[窗口与原始来源](analysis/bmk-l1-tdmpc2-adarep/release-supplement/natural_windows.csv) · [等工作量配对](analysis/bmk-l1-tdmpc2-adarep/release-supplement/equal_work_pairs.csv) · [GPU 忙时配对](analysis/bmk-l1-tdmpc2-adarep/release-supplement/normal_trace_equal_work_pairs.csv)

沿用原 CPU 配额干预的 36 个回合、6 个独立 seed。在每个 seed 的相同 50 步逻辑窗口配对正常与受限耗时，60 个窗口按 18 次及以下、19–20 次和 21 次及以上重规划分组。高组与低组的完整窗口减速差为 **+0.37 个百分点**，95% 区间 **[−8.15, 10.48]**。控制器减速差为 **+4.27 个百分点**，区间 **[−3.24, 10.78]**。本次自然比例范围内，完整交互窗口的敏感性随重规划比例增加而变化的证据不足。[配额窗口与分层](analysis/bmk-l1-tdmpc2-adarep/release-supplement/quota_windows.csv) · [按 seed 的高低组差异](analysis/bmk-l1-tdmpc2-adarep/release-supplement/quota_seed_contrasts.csv)

按回合拆分原配额数据，平均增加约 **1,002 ms**，其中控制器 **646 ms**，环境执行及动作校验 **349 ms**，其余约 **8 ms**。两份既有正常运行 Nsight 时间线中，匹配动作的 CUDA 提交次数中位数为重规划 **48 次**、复用 **14 次**，提交 API 区间并集为 **1.64 ms** 与 **0.117 ms**，首尾 GPU kernel 间的空隙为 **2.73 ms** 与 **0.420 ms**。GPU kernel 并集为 **4.49 ms** 与 **0.036 ms**。这些范围可重叠。正常运行的时间线说明两条路径的主机提交与 GPU 活动差异，配额数据给出额外时间所在阶段。[回合配额阶段拆分](analysis/bmk-l1-tdmpc2-adarep/release-supplement/quota_time_decomposition.csv) · [正常条件匹配动作时间线](analysis/bmk-l1-tdmpc2-adarep/release-supplement/normal_trace_matched_actions.csv) · [已有时间线窗口的 GPU 忙时](analysis/bmk-l1-tdmpc2-adarep/release-supplement/normal_trace_gpu_busy_windows.csv)

补做 seed 106、101 两组正常和受限的完整 Nsight 回合，沿用相同四个 CPU 核和 6 ms / 10 ms 限额，按 AB/BA 顺序运行。四条轨迹的动作、回报和逻辑签名均与原回合一致，采集前后均未检出其他 GPU 计算进程，受限容器产生 cgroup 节流。匹配的重规划动作新增墙钟 **9.41 ms**，GPU kernel 并集仅增加 **0.0067 ms**，首尾 kernel 间空隙增加 **5.76 ms**，CUDA launch API 区间增加 **2.49 ms**，提交和 kernel 次数保持相同。匹配复用动作新增墙钟 **0.259 ms**。两组时间线支持主机提交与 GPU 执行间隙对重规划减速的作用，量级包含同一限额下的 profiler 开销，适用范围是所测匹配动作。[配额两条件时间线对比](analysis/bmk-l1-tdmpc2-adarep/release-supplement/quota_timeline_summary.json) · [逐 seed 匹配差值](analysis/bmk-l1-tdmpc2-adarep/release-supplement/quota_timeline_deltas.csv)

固定间隔对照下，AdaReP 在相同 10 个 seed 上少调用规划器 **20.60%**，完整回合平均多用 **1.33%** 时间，95% 区间 **[0.10%, 2.97%]**。两者归一化回报差为 **−0.011 个百分点**，区间 **[−0.30, +0.45]**。这组对照同时保留策略路径与额外观测成本。Walker 的既有 G1–G3 结论适用于任务调用动态性和已测 CPU 配额轴。当前补充证据尚不足以用单实例 Walker 证明保留复杂释放依赖对硬件选型的必要性。[补充汇总和统计](analysis/bmk-l1-tdmpc2-adarep/release-supplement/summary.json) · [补充实验图](figures/Fig_L1_release_and_quota.pdf)

## L3 SceneStreamer 与 WorldParticle 有限预筛

两个候选先校验官方资产和样本划分，再用真实权重完成小样本烟测及 T0。逻辑采集单独执行。H100 测量范围的运行前后均未检出其他 GPU 计算进程，计时以各次占用记录为界。代表性物理流量只在看到实际 GPU 执行差异后采集。保持模型、生成策略、硬件配置和对应采样范围固定。[预筛设计](analysis/bmk-l3-screen/screen_plan.json) · [预筛汇总](analysis/bmk-l3-screen/summary.json)

### SceneStreamer

使用 ICLR 2026 作者代码及 **55,428,755 字节**的 `scenestreamer-full-large.ckpt`。从仓库的 `data/20scenarios` 按预先固定的顺序选 2 个烟测场景和另外 6 个 pilot 场景，均为作者提供的训练示例。每个场景固定 19 个 Motion 步、seed 61、top-p 0.95、temperature 1，固定 128 Agent 输入输出上限检查且不裁剪场景。6 个场景各有两次预热后 T0 和一次轻量运行，轨迹均逐值一致。端到端生成墙钟范围 **1.36–13.31 s**，P90/P10 为 **3.21×**，包括主机提交与 GPU 执行时间。[ICLR 论文](https://proceedings.iclr.cc/paper_files/paper/2026/hash/8a8ce53beb3775522305e0a6033d4455-Abstract-Conference.html) · [权重与版本](deployment/bmk-l3-scenestreamer/checkpoint_manifest.json) · [逐场景结果](analysis/bmk-l3-screen/scenestreamer_scene_metrics.csv)

每个场景只启动一个生成工作流，本次没有得到工作流释放变化的 L1 证据。场景内实际 decoder 调用数随生成状态为 **27–160**，属于 L2 的调用路径变化。固定 Motion 步和稀疏注意力调用模板后，19 个步位置在六场景中都可配对，实际边数 P90/P10 随步位置为 **3.38–6.32×**。该范围对应 L3 的查询、缓存和边索引形状变化。按 19 步累计，Motion 稀疏边数为 577,272–14,957,552，P90/P10 为 **6.01×**。各场景可见 Agent 数为 5–62，114 个 Motion 步共观察到 **0 次加入和 0 次退出**。旧在线入口调用发布模型缺失的 `encode_scene`。当前作者演示入口使用记录中的初始 Agent，后续生成 Agent state 与淘汰未启用。[作者演示入口](https://github.com/VAIL-UCLA/SceneStreamer/blob/d52e3065ad53f50245c31a955afadce58b1ae51b/scenestreamer/infer/scenestreamer_generator.py#L2451) · [同一步注意力边统计](analysis/bmk-l3-screen/scenestreamer_same_step_edges.csv) · [旧入口运行记录](runs/bmk-l3-scenestreamer/smoke-cpu-v3/host.log)

同一 Motion 步（索引 8）在两个自然规模端点均执行 8 次相同模板的稀疏 Attention。先用 GPU 活动时间筛查真实执行差异，再对同一范围使用 NCU 应用范围采集。两类实测输出均与原 T0 轨迹一致。两个场景的地图 Token 和 Agent 数同时变化，所测时间与 HBM 倍数适用于这一对示例的联合规模差异。

| 单步实测 | 5 Agent | 62 Agent |
| --- | ---: | ---: |
| 实际输入 Token | 27 | 312 |
| 缓存 Token | 136 | 1,640 |
| 首个地图 Attention Q / K 输入 | 1×28×128 / 1×1,033×128 | 1×312×128 / 1×2,621×128 |
| 稀疏边实例 | 59,924 | 1,601,480 |
| GPU kernel 数 | 969 | 977 |
| GPU kernel 忙时 | 4.35 ms | 33.44 ms |
| HBM 读 / 写 | 0.153 / 0.319 GB | 12.889 / 12.234 GB |
| HBM 总流量 | 0.471 GB | 25.12 GB |

[匹配范围、逻辑形状和原始计数索引](analysis/bmk-l3-screen/scenestreamer_motion_probe.csv)

后续核对 GitHub 与官方 Space 的公开版本，二者的旧动态入口均在 full-large 初始化时报同一接口错误。按用户确认补做了六条真实轨迹回放，验证 **15 次加入和 82 次退出**进入模型有效输入。65 对同阶段退出对照的 Motion 稀疏边数按场景汇总后下降 **4.42%**。同一无信号灯场景的加入和退出代表对中，CUPTI 忙时两次分别增加约 **6.8%–6.9%** 和减少约 **4.0%–4.6%**。加入发生在启动期，回放保持真实记录的 Agent 状态，模型自主管理人口仍待验证。[在线兼容性与回放报告](analysis/bmk-l3-scenestreamer/ONLINE_REPLAY_REPORT.md)

### WorldParticle

下载前核对 `fancy_fluid` 文件及空闲空间，实际资产总量 **2.163 GB**。其中正式 checkpoint 为 1,880,632,297 字节，配置 2,156 字节，验证列表 69 字节，训练列表 621 字节，验证 ID 66、187、101 分别为 93,993,402、94,064,397、94,068,151 字节。验证 ID 均与作者训练列表互斥。H100 使用严格加载的官方权重。按固定帧起点 0、120、300，各执行 8 步，收集 9 个自然窗口、两次预热后 T0 及单独逻辑观测。[作者代码](https://github.com/WorldParticle/WorldParticle/tree/b8e37b854f2af3fc9bfd7fc150cfc01cba4a092e) · [官方数据](https://huggingface.co/datasets/wclw1021/WorldParticle/tree/2ca8d1a7d0ef1fcffe8d143fe6aa107bbd234b13/fancy_fluid) · [资产大小与 SHA256](deployment/bmk-l3-worldparticle/asset_plan.json) · [验证划分审计](deployment/bmk-l3-worldparticle/verified_validation_assets.json)

每个窗口均为 7,020 粒子、60,000 个障碍点、109 个 Super Token。ContinuousConv 流体和障碍输入分别为 `7020×5` 和 `60000×3`，查询均为 `7020×3`。首层自注意 Q/K 均为 `1×7020×1152`，解码交叉注意 Q/K 为 `1×7020×1152` 和 `1×109×1152`，各层形状在样本中固定。权重恢复后的实际搜索半径为 **0.1125**，配置文件名义半径为 **0.054**。按恢复值独立计算，9 个窗口首步的流体和障碍边数均与真正传入 ContinuousConv 的数量一致。[实际搜索半径独立核对](analysis/bmk-l3-screen/worldparticle_validation_inputs.json)

任务目录内构建作者默认 FlashAttention 2.8.3，并核验运行时确实使用该后端。9 个窗口的流体边数 P90/P10 为 **1.204×**，障碍边数为 **1.731×**，总卷积边为 **1.076×**。各窗口的注意力查询与键逻辑配对数固定为 3,728,432,792。预热后的 GPU 流区间为 **386.60–406.50 ms**，P90/P10 为 **1.033×**。同配置使用作者 SDPA 分支得到 **1.024×**。实测边数变化部分抵消，注意力规模保持固定。[FlashAttention 配置](runs/bmk-l3-worldparticle/pilot-h100-flash-v1/run_config.json) · [主要窗口结果](analysis/bmk-l3-screen/worldparticle_window_metrics.csv) · [SDPA 对照](analysis/bmk-l3-screen/worldparticle_sdpa_window_metrics.csv)

两个邻接规模端点每个窗口均执行 13,554 个 GPU kernel。总卷积边从 1,181,052 增至 1,282,754，GPU kernel 忙时从 **322.71 ms** 到 **315.93 ms**，相差约 **2.1%**，低于 10% 的预筛触发值。WorldParticle 的 HBM 流量未采集。GPU 活动范围与原 pilot 使用相同起始帧、权重和推演长度，数值级轨迹复现仍受下述因素影响。[GPU 活动和轨迹差值](analysis/bmk-l3-screen/worldparticle_gpu_activity.csv)

FlashAttention 和 SDPA 的九个窗口各自均完成有限值轨迹，两次无插桩轨迹的摘要在每个窗口均有差异，九组轻量与 T0 配对也均超出预设逐值容差。SDPA 无插桩复跑的最大位置分量差为 0.00038–0.00410。同输入的单步诊断观察到邻居集合和计数一致，索引顺序不同，首层两个卷积分支的浮点特征已出现细微偏差。将每个查询的邻居和对应权重排序后，两条卷积分支均逐值一致，单步完整轨迹仍有残差。在排序基础上启用 PyTorch 确定性算法和固定 cuBLAS 工作区后，该输入的两次单步位置与速度结果均逐值一致。此配置只在一个 SDPA 输入的单步诊断中验证，计时使用作者原行为。[SDPA 自然复跑](analysis/bmk-l3-screen/worldparticle_reproducibility.json) · [同输入邻接对照](runs/bmk-l3-worldparticle/repeatability-h100-sdpa-v1/repeatability_diagnostic.json) · [排序诊断](runs/bmk-l3-worldparticle/repeatability-h100-sdpa-ordered-v2/repeatability_diagnostic.json) · [确定性单步诊断](runs/bmk-l3-worldparticle/repeatability-h100-sdpa-deterministic-v1/repeatability_diagnostic.json)

按本轮所测资源差异，SceneStreamer 为替换 ProSim 后优先保留的 L3 候选，适用论点为跨场景的真实稀疏算子规模变化。WorldParticle 适合作为固定粒子规模下邻接变化的对照。正式准入所需的独立覆盖、质量和资源扰动证据未完成。[两项准入状态](BENCHMARK_DECISION.csv)

## L3 ProSim 历史备选证据

作者正式权重配合 `no_text` 配置完成了 3 个不同场景的烟测，随后在另外 12 个公开作者样例上做 pilot。每个场景有 3 次预热后 T0，另有轻量观察。12 个场景均输出有限值的完整 80 步闭环轨迹，轻量与 T0 配对均在约定容差内。原生闭环轨迹 ADE 中位数为 1.28 m，P10/P90 为 0.69/2.39 m。质量适用范围是作者的 `waymo_train` 示例。[样本、版本和运行配置](deployment/bmk-l3-smart-prosim/IMPLEMENTATION.md) · [Pilot 汇总](analysis/bmk-l3-prosim/pilot-v1/summary.json)

固定模型内，每个场景都执行同一模板的 120 次稀疏注意力，累计实际边实例数从 152,772 到 3,192,066，P90/P10 为 **3.84×**。每次调用都记录实际边索引形状、顺序摘要和最大入度。前向耗时 P90/P10 为 **1.08×**，CPU 预处理为 **3.14×**。在按边数探索性划分的高低各 4 场景中，前向耗时中位数为 313.06/293.01 ms，CPU 预处理为 346.65/120.53 ms。端到端差异主要与 CPU 预处理相关。注意力 FLOPs 的可复算部分只涵盖点积和带权聚合，正式 G1/G2 仍缺独立验证场景、完整范围及物理 HBM 证据。[逐场景数值](analysis/bmk-l3-prosim/pilot-v1/scene_metrics.csv) · [实际边数分布](figures/Fig1_L3_natural_sparse_edges.pdf) · [阶段耗时](figures/Fig2_L3_pilot_stage_time.pdf)

在上述 8 个场景的探索性复测中，高低边数组的注意力 GPU 流区间中位数为 177.74/174.49 ms。CPU 剖析把高开销场景中的较大时间增量定位到车道地图向量化、数组转换及排序。另有场景 3 在原测量批次超出轨迹配对容差。默认配置的 8 次无插桩复测中，28 个两两比较有 12 个超出容差。启用 PyTorch 确定性算法与 cuBLAS 工作区限制后，该场景 8 次 T0 逐值一致，轻量和 GPU 计时输出也一致。底层触发算子及跨硬件适用范围待验证。[GPU 阶段诊断](analysis/bmk-l3-prosim/pilot_gpu_attention_stage.json) · [CPU 预处理剖析](analysis/bmk-l3-prosim/pilot_cpu_stage_profile.json) · [轨迹复测](analysis/bmk-l3-prosim/scene3_reproducibility.json)

用同样的确定性设置复跑原 12 场景，各场景 3 次 T0 与一次轻量输出的 72 个两两比较全部逐值一致。12 场景的实际边数分布不变。确定性设置的前向中位数为 552.47 ms，默认配置为 298.38 ms。复跑提供可重复性和额外开销证据，独立场景数仍为 12。[确定性复跑](analysis/bmk-l3-prosim/pilot-deterministic-v1/summary.json) · [72 个轨迹比较](analysis/bmk-l3-prosim/pilot-deterministic-repeatability.json)

## L2 部署进度

已核对固定 WorldCache 提交、Cosmos 2B 后训练权重、文本编码器、Guardrail 及其依赖版本和两个官方 I2W 示例。用户开通许可后，六项资产均通过授权访问检查。原 VAE pin 已由官方更正版本替换，原分支返回 404。大权重在服务器官方链路上多次中断，已切换到保留字节的范围续传并核对源端 SHA256。用户已确认无现成共享缓存。运行时另有 NVIDIA 大 wheel 远端 ZIP 读取失败，使用官方发布摘要校验的本地 wheel 修复依赖解析。[L2 部署审计](deployment/bmk-l2-cosmos-worldcache/SOURCE_AUDIT.md) · [NVIDIA VAE 修复](https://github.com/nvidia-cosmos/cosmos-predict2.5/commit/57f4022)

FlashAttention、NATTEN 和 Transformer Engine 三个固定版本的官方 wheel 已通过摘要校验，CUDA 12.8 环境解析出 255 个锁定条目。缺失的 Python 3.10 编译头文件已在隔离镜像内补齐，并通过 C 编译检验。模型资产约 26.4 GB，本机保留已收到的分段，按用户安排由其他机器准备权重。配对烟测等待权重完整校验和真机 CUDA 环境验证。[CUDA 环境锁](deployment/bmk-l2-cosmos-worldcache/uv.lock) · [Python 编译检查](deployment/bmk-l2-cosmos-worldcache/compiler_header_validation.log) · [已收分段记录](deployment/bmk-l2-cosmos-worldcache/download_progress.jsonl)

预备烟测统一为 I2W、704×1280、77 帧、35 步、seed 0，保持厂商提示和视频安全检查开启。四段视频须完整解码并核对真实复用事件。正式质量另需要协议认可的评估方案。PAI-Bench-G 标注许可为 CC BY-NC 4.0，其作者 VQA 默认使用 72B 模型和八路并行，当前单 H100 下尚无经验证的等效质量流程。[PAI-Bench-G 数据卡](https://huggingface.co/datasets/shi-labs/physical-ai-bench-generation) · [作者评估方案](https://github.com/SHI-Labs/physical-ai-bench/tree/main/generation)

从固定 PAI-Bench-G 元数据的 1,044 个条目中，已按官方内容类别预选不重叠的 6 个 pilot ID 和 24 个正式候选 ID，按样本分出 14/5/5 的正式训练、验证与留出集合。该清单用于后续输入准备。正式参数和质量评估需要在烟测与 pilot 后冻结。[候选场景清单](deployment/bmk-l2-cosmos-worldcache/pai_bench/input_candidate_manifest.json)

6 个 pilot 的官方首帧、提示和物理评估题目已下载并保存摘要。第 6 个样本曾遇到 TLS 连接中断，续跑复用前五个已验证样本后成功。用户确认先完成配对烟测和 pilot，正式质量评分等资源就绪。计划在烟测通过后执行六场景的两种方法，记录完整视频、端到端与去噪时间、实际前向分支及所执行的 Block，并单独标记首次请求。[已验证的 pilot 输入](deployment/bmk-l2-cosmos-worldcache/pai_bench/pilot/prepared_inputs.json)

## G3、G4 与证据索引

Walker 的 G3 仅在实验容器内施加 CPU 执行配额，两组使用相同 CPU 核和单线程配置。标定中 CPU 计算服务下降 59.27%，GPU GEMM 与流式带宽分别变化 −0.02% 和 −0.13%。6 个训练 seed 各 3 对完整回合共 36 次，动作、回报、分支计数和逻辑签名均与正式参考一致。受限条件下，重规划动作耗时增加 **48.40%**，复用增加 **22.07%**，两者减速差 **26.34 个百分点**，95% CI 为 **[12.16, 30.06]**。完整回合耗时增加 **59.99%**，95% CI 为 **[54.74%, 70.60%]**。结果限于所测试的 CPU 执行配额。G4 需要经过验证的等物理预算 Chiplet 评价器和留出集排序证据，现有工程模型仍缺适用域验证。[干预设计](analysis/bmk-l1-tdmpc2-adarep/formal/g3_design.json) · [标定数据](analysis/bmk-l1-tdmpc2-adarep/formal/g3_calibration.csv) · [资源敏感性结果](analysis/bmk-l1-tdmpc2-adarep/formal/g3_sensitivity.csv) · [G4 缺失证据](analysis/G4_NOT_ESTABLISHED.md)

用 2 个验证 seed 和 2 个测试 seed 的 24 次留出回合测量，检验本机两档 CPU 配额的预测误差。逐回合分支计数估计在测试集的耗时中位绝对相对误差为 **2.02%**，训练分支分布估计为 **2.61%**。本机预测初筛样本有限，正式 G4 仍等待同物理预算架构设计比较。[H100 局部验证](analysis/bmk-l1-tdmpc2-adarep/formal/g4_validation.md)

- 自然动态性、质效和物理观测图保存在 `figures/`，每张图有对应绘图输入。[L1 质效图](figures/Fig2_L1_quality_and_time.pdf) · [L1 动态事件](figures/Fig1_L1_natural_replanning.pdf) · [动作工作量与运算强度](figures/Fig2_L1_action_demand.pdf) · [CPU 配额干预](figures/Fig3_L1_CPU_quota.pdf)
- `runs/` 保留采样配置、原始时间、质量、IR 和 profiler。正式 L1 样本及失败清单可以直接定位到每个回合。[正式样本](analysis/bmk-l1-tdmpc2-adarep/formal/samples.json)
- 准入级别、证据路径、SHA256 与范围限制按候选写入 `analysis/*/gate.json`。总摘要可由 `scripts/phase0_decisions.py` 复算。[准入表](BENCHMARK_DECISION.csv)
- IR 归档保留通过的 209 份 L1 和 37 份 ProSim 逻辑清单，以及原 Cheetah pilot 的 6 份未完成记录。两项新 L3 候选的范围与逻辑记录见有限预筛。[IR 验证索引](analysis/ir_validation.json) · [L3 预筛汇总](analysis/bmk-l3-screen/summary.json)
