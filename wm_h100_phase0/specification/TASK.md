# Phase 0 | H100 上 WM Benchmark 部署与准入任务

版本：v1.0 · 2026-11-24 · 面向 Codex 执行

## 1. 研究目标与非目标

为动态计算图驱动的 Chiplet 软硬件协同 DSE 筛选三个真实、可复现、具有设计决策价值的 WM benchmark。不是追求任何动态性都越大越好，而是检验动态性是否改变计算/访存需求的组成、资源敏感性以及最终设计选择。结果可以否定研究假设。

- L1 Workflow Graph Dynamics：应用实际可独立提交/管理的任务实例、依赖、生成、取消、循环次数变化。
- L2 Operator Graph Dynamics：固定任务边界内逻辑算子、模块及依赖变化。
- L3 Resource Demand Dynamics：固定逻辑算子模板内的 Shape、稀疏度、访问索引及逻辑资源需求变化。
- Data Object：跨层对象的逻辑 ID、版本、大小、生产消费关系、生命周期。不把硬件缓存命中率、物理驻留和执行延迟写入软件需求。

四个统一 Gate：G1 真实动态性；G2 实际性能与计算/访存影响；G3 硬件敏感性；G4 DSE 决策价值。详细通过标准见 QUALIFICATION_PROTOCOL.md。一个 benchmark 以主动态性为主，其他层同时变化必须记录，不能隐去。

本轮不训练大模型、不开发完整 Chiplet 模拟器、不优化 benchmark 本身、不要求新方法获胜、不要求三层都出现架构排序反转。禁止用循环次数/分辨率/阈值/Batch 的手动变化冒充固定配置下的自然动态性。受控扫描只用于机理分析。

## 2. 执行约束和 Phase0-A 前置检查

优先复用已有项目的环境、模型及合法数据，建立独立目录（建议 `wm_h100_phase0/`），每个模型独立 venv/conda 或用户有权限使用的容器；锁定 git SHA、补丁、checkpoint SHA256、数据 split/ID、配置、精度、随机种子、实际命令。外部依赖按官方仓库在固定 commit 下的文档核验，不安装来源不明的权重或脚本。不要擅自使用或输出凭证；gated 模型需要用户已授权账户，若无权限记录 blocked。

默认以单张完整 H100 为测量基线；若现场只有 MIG 或共享 GPU，记录限制，隔离不足时不能声明独占完整 H100 数据。预检至少记录：

```bash
nvidia-smi -L
nvidia-smi -q
nvidia-smi topo -m
nvidia-smi --query-gpu=name,uuid,driver_version,memory.total,clocks.sm,clocks.mem,power.limit --format=csv
lscpu
numactl --hardware  # 若已安装
cat /proc/self/status | grep Cpus_allowed_list
free -h
df -h
nsys --version
ncu --version
```

同时记录 CUDA runtime/toolkit、PyTorch、cuDNN、attention backend、编译/graph capture 模式、TF32/AMP/dtype、CPU affinity/NUMA、CPU quota、GPU 温度/时钟/功耗、MIG/MPS、其他进程、容器/作业调度限制、磁盘可用空间与网络权限。上述命令不存在/字段不支持应记录，不强行安装系统包。确认实际 H100 型号（SXM/PCIe/NVL、显存容量）和 profiler 权限；用小型 GEMM 与 streaming copy/triad 核验 CUDA 与计数器。不要预设峰值规格。

预算：建议 Phase0 总计不超过已有授权范围内的 24 GPU·小时（若原有额度更低，以原有为准）；其中 L2 12、L1 5、L3 5、公共标定及机动 2。多卡按 GPU 数×时间累计。仅建议上限，不是新增资源授权。先 smoke 再估算正式运行成本；预算不足先保留自然动态性样本和无 profiler 时间，缩减 ncu 采集范围，保留完整 holdout 划分；不足则标记 partial，不能降低 Gate 阈值。每模型部署排障建议最多 2 轮实质修复/4 小时墙钟（等待授权不算修复但应及时切换其他任务）。不修改共享驱动、MIG、MPS、功率或时钟，除非已有明确管理授权；不 sudo、不重启、不停止其他用户进程。所有可逆干预记录原值、恢复及实际生效证据。

交付 `platform/`、`deployment/` 和 `budget.csv`。依赖检查可并行，正式测量默认串行独占同一 GPU。同一模型的不同方法使用同一环境、输入、checkpoint、dtype、backend 与计时口径。

## 3. Phase0-B 部署矩阵（先 L2、再 L1/L3；预检并行）

### BMK-L2 | Cosmos-Predict2.5-2B + WorldCache（优先）

官方：https://github.com/umair1221/WorldCache；基础模型：https://github.com/nvidia-cosmos/cosmos-predict2.5；论文：https://arxiv.org/abs/2603.22286 。

1. 固定 WorldCache 仓库 commit，优先使用其集成的 `Models/Cosmos-Predict2.5` 和作者支持的 `2B/post-trained`，检查 git-lfs / HF 模型许可、依赖及驱动兼容。仓库 README 提供 conda Python 3.10 和 `uv sync --extra=cu128 --active --inexact` 示例；实际以 checkout 的 setup 文档为准，不能盲目升级 H100 驱动。官方 Cosmos 当前文档要求 Linux x86-64、glibc>=2.35 和适配 CUDA 12.8.1 的驱动 >=570.124.06；版本差异先核对。若已有兼容环境优先复用。保留真实 checkpoint 与配置哈希。
2. 在同一代码版本实现 baseline（WorldCache 关闭）与 WC（开启原始作者机制），均使用 I2W 模式、固定分辨率/帧数/去噪步数/采样器/CFG/精度/seed 等。先使用 README 的正式推理入口，检查 `--help` 和参数源码，不把以下命令片段当成已经验证的完整启动命令：

```bash
# 从 WorldCache 根目录，根据实际输入 JSON/配置补齐选项
CUDA_VISIBLE_DEVICES=<allocated_gpu> python Models/Cosmos-Predict2.5/examples/inference.py \
  -i <input.json> -o <output_dir> --inference-type=image2world --model 2B/post-trained
# WC 组：使用同一入口与配置，额外启用 --worldcache_enabled 和冻结的官方算法参数。
```

不擅自关闭模型安全机制；若官方示例需不同选项，核对输入及计时范围。优先使用作者公开 PAI-Bench I2W 输入及评估协议；若合法可获得性受限，使用有来源的公开场景集并标为本地 workload，不冒称 PAI-Bench。质量评价不可仅靠 baseline 图像逐像素相等或 PSNR。官方物理合理性/质量评分优先；否则报告可复现的适用指标（例如与真实参考帧的误差/一致性）及限制，不虚构质量分。质量门限见统一协议。
3. Smoke：2 个不同内容输入 × baseline/WC，确认每个完整视频生成、文件可解码、形状正确、WC 真实触发；用无插桩和轻量插桩验证输出/分支。若只能通过改变模型或分辨率才能运行，重新冻结两组相同配置并报告差异；若仍 OOM/依赖阻塞，记录，不替换为随机权重或伪造跳层。可选 WAN2.1 + WorldCache 仅作后续另名候选，非自动本轮替换。
4. Pilot 6 个独立场景；正式目标 24 个新场景（低/中/高运动或内容变化按可观测输入特征预先分层，每层8个）。如果数据没有合理运动标签，预先冻结非结果导向的分层/随机抽样方法；不能根据实际速度或跳过率选主样本。每场景每方法 3 次计时（固定 seed；额外 seed 探索单列）；深度 profile 代表性 6 个（见协议）。自然分布与分层样本分别标注。保证 baseline 与 WC 成对相同输入、相同 seed 与相同输出规格。
5. 插桩：请求→去噪 step（固定 L1 边界）→逻辑 Block/算子（L2）。记录探测 Block、漂移分数/阈值/分支原因、实际执行 Block ID、跳过 ID、特征近似/光流/插值等实际执行算子、历史特征 ID/版本/生产消费及逻辑读写，记录所有 step（包括强制初始化/最后步）；标注适合比较的可复用 step。不要用 `skip_ratio × full FLOPs` 代替真实执行统计。GPU op fusion/attention backend 属物理执行观测。
6. 重点 G1：固定阈值策略（允许算法内部自适应）、seed/shape/步数后自然产生 Reuse/Recompute 两条路径；同一 step index 跨输入比较，以及同一视频不同 step 比较（避免把固定时间表当作输入动态性）。G2：对比同形状同一步或同阶段两路径的逻辑 FLOPs、读写对象、H100 HBM bytes、时间；同时测完整请求和 DiT 阶段（包括探测与缓存管理）。G3：计算服务速率 vs HBM/存储压力的敏感性、跨步复用窗口和逻辑 live bytes。G4：计算/带宽/SRAM 资源权衡；H100 上的结果只能标定或代理筛查。
7. 硬件无关性：使用 `Feature Reuse/Recompute` 而非硬件 cache hit/miss。查明分支是否仅依赖算法内容、已有逻辑特征和固定规则；历史特征物理位置/显存分配/硬件 cache 不得作为逻辑图输入。若显存不足直接触发重算、算法读 wall clock/设备信息，标记 HW-feedback；该部分不可作为纯 L2 的主证据。若数值精度变动影响判定，分开报告。不要人为清除软件特征缓存制造 miss。

### BMK-L1 | TD-MPC2 + AdaReP

官方：https://github.com/nicklashansen/tdmpc2；AdaReP：https://arxiv.org/abs/2606.23079（正文及附录算法）。

1. 检查官方 checkpoint 和 DMControl 单任务配置；原始仓库 README 单任务 checkpoint 通常 `model_size=5`，多任务模型使用匹配配置，不混用。选择 3 个有正式权重、可运行的不同控制任务（建议 walker-walk、cheetah-run、finger-spin；若不可得用官方清单内替代并记录），CPU 侧 MuJoCo 无头执行。使用官方环境，H100 CUDA 推理。示例入口（实际从 checkout 确定工作目录）：`python evaluate.py task=<task> model_size=5 checkpoint=<path> seed=<seed>`，先核对 config 支持。关闭非必要渲染/保存视频和外部日志上传，三个方法保持一致。记录 CPU threads/BLAS、MuJoCo 版本。
2. 三个方法：A 原始 step-wise MPC；B 固定间隔重新规划（interval 在 pilot 中按论文/相同质量原则冻结）；C AdaReP。先检索原作者是否有正式实现，无法获得按 Section 4 和附录 0.B.2 实现可审核 wrapper：缓存动作序列与预测状态、比较实际与预测 latent、局部敏感度/平滑、阈值更新、计划耗尽和 reset/terminal；不修改 learned world model 或规划目标；明确 NFE 定义并计入监控、预测、敏感度额外模型调用。将 `paper_reproduction` 与 `official` 区分，记录算法项对照和任何偏差。若无法忠实复现，保留 TD-MPC2 作为低动态对照，不能把固定阈值 toy wrapper 称为 AdaReP。
3. Smoke：至少一任务两 seed，完整官方 episode；检查模型已加载、动作合法、得分合理，复用时跳过真实 planner、超阈值/计划耗尽时重新调用；检查分支与模型调用数的事件因果关系。测试计划耗尽、episode 重置、终止、监控数值非有限、逻辑缓存失效等。forced branch 只作单元测试。
4. Pilot：每任务2个 seed，共6个 episode/方法，可调整一次阈值配置，冻结后不再按结果调参。正式：每任务10个独立 seed/初始状态，共30个 episode/方法，默认官方 episode horizon。相同 seed 在三方法配对，动作导致轨迹不同属正常，必须比较 reward/success/有效步数，并报告终止差异；不声称不同 policy 轨迹完全相同。每个 seed 重复 3 次测时；不能复现时保留所有并量化分支变异。若每个 episode 太长，预算不足可先减少重复或样本（标 partial）；不剪掉困难/慢 episode。按 episode 内相同步长或固定逻辑窗口补充比较，不能用早结束造成的更少工作宣称加速。
5. 插桩：环境观测/状态编码→预测偏差监控→规划器是否生成→动作执行→环境步。任务层记录 plan ID、重规划 trigger、actual/predicted latent 的逻辑关系、cache plan cursor、每轮迭代 I/候选 K/horizon H（配置及实际值）、NFE（逻辑状态预测与实际模型调用分别记）、CPU/GPU 计算及 H2D/D2H；输出 return/normalized score、episode length、任务成功率。记录任务暴露与 ready/submit/start/end；不要把所有模型内部 batch 样本当成独立 L1 任务。
6. G1：只在 C 固定 AdaReP 策略下验证自然 replan/reuse 波动；A/B/C 的收益比较不能替代自然变化。自然环境为主；额外有界扰动可参考 AdaReP 论文，必须独立标记为合法受控仿真，不把任意随机噪声或更改阈值当自然分布。G2：同任务/步数下不同重规划密度的实际规划次数、逻辑 FLOPs、CPU/GPU 成本、HBM bytes（GPU 部分）及端到端响应，监控开销不排除。G3：重点 CPU 并行服务和 GPU compute 供给（以及 CPU/GPU 依赖/启动开销）；若 5M 模型受 launch 或串行控制主导，诚实记录，而非强行扩大模型。G4：CPU/NPU 资源配比与固定架构下的映射；区分 H100 host CPU 的变化与未来 CPU Chiplet 实际配置。
7. 至少做一组固定规划参数、相近规划调用次数但时间分布不同的真实窗口（如果自然样本具备），检验时序效应；若不具备，报告只验证了调用频率与工作量，不宣称已隔离任务拓扑效应。可做因果一致的固定逻辑轨迹 replay 分离硬件影响，但主结果保留真实闭环。

### BMK-L3 | SMART；权重/数据阻塞则 ProSim

SMART：https://github.com/rainmaker22/SMART；论文：https://arxiv.org/abs/2405.15677 。

1. 先检查实际可取得且合法的预训练 checkpoint、模型配置、Waymo Open Motion Dataset (scenario protocol) 数据与许可。README 权重部分为计划发布描述，不能把文件名或随机权重当可用权重。若已有授权本地 checkpoint，核验来源/哈希及评估结果。用独立 conda/env（按 `environment.yml`/requirements/PyG 版本），核实 CUDA/PyG 扩展、Waymo API。只预处理需要的真实验证子集，不下载全部训练集，不训练。
2. README 给出 `python data_preprocess.py --input_dir <raw_dir> --output_dir <processed_dir>` 与 `python eval.py --config <config_path> --pretrain_ckpt <ckpt>` 示例；从固定 commit 解析正式闭环 rollout 入口。Smoke 3 个真实场景：完整 rollout、正确轨迹、无异常、同 seed 复现；固定模型、模拟长度/步数、rollout 数、batch、邻域阈值、精度与推理实现。若权重/许可/依赖无法及时解决，直接执行后备，不停其他任务。
3. 后备 ProSim：https://github.com/Ariostgx/ProSim 。官方提供 `prosim_demo_model.ckpt` 与 demo 数据、文本 prompting notebook（需要 Llama3-8B-Instruct 权重）。核实 demo/合法权重和是否有不需 LLM 的结构化 prompt/rollout 路径；若没有，按官方 demo 执行且固定 prompt 生成机制，分别计时 text encoder 与 WM rollout，不能隐藏 LLM 时间。将 demo notebook 转为可命令行复现的脚本并保存 diff。若只有少量 demo，先 smoke，正式多场景覆盖不足则 G1/G2 partial 或 blocked，不能用复制场景充数或把 ProSim 结果称为 SMART。无需并行完成两个 L3 正式模型；SMART 成功则 ProSim 不做主矩阵。
4. Pilot 12 个场景；正式目标 90 个新场景（按原始 Agent/地图规模的预先冻结分位或固定区间分三层，各30；若不足如实降低覆盖并标记）。每场景固定 seed 重复 3 次，完整官方仿真长度；保留 agent 数变化和多个 step，不能把 step 当独立场景。保存输入 ID、Agent/地图原始统计、质量评估和 split。保留真实场景，不用随意删除交通参与者制造主结论。
5. 采集：每 step 的有效 Agent/Map/Motion Token 数、邻接索引/实际边数、padding/掩码前后实际 shape、稀疏 gather/scatter 与 attention 算子、FLOPs、逻辑对象及访问模式、CPU 邻居搜索/图构建与 GPU 推理时间、HBM bytes、实际 SM 执行情况。若代码使用 radius graph 等规则，记录其配置及实际输出，不直接套论文距离阈值或复杂度到不同版本。确认稀疏执行真减少了工作（而非只 mask dense 计算）；地图图/交通邻接图不是软件任务/算子 DAG，它是 L3 的输入数据结构，除非实际触发 L2 拓扑变化。
6. G1：固定模型、相同逻辑算子模板和仿真长度下，自然场景或时间步的 shape/实际处理边数/索引模式发生变化；将动态模块变更另标 L2。G2：分层比较完整 rollout、单步、Attention/图构建时间、计算和真实 HBM traffic，确认不是 I/O/预处理主导。G3：考察 compute 与 irregular memory/CPU 邻居构建敏感性。G4：优先 compute:bandwidth、SRAM/数据局部性设计轴。进一步寻找 Agent 数相同、地图规模相近而邻接边数不同的自然场景配对；没有足够合法对照则不声称排除了工作量/场景差异。

## 4. Phase0-C/D/E 顺序及停止条件

C：G1 自然动态性 + 逻辑 IR；D：G2 性能、逻辑计算/访存与真机 HBM；E：G3 资源干预/模型标定和 G4 设计价值筛查。按照协议逐个 benchmark 过关；如果 G1/G2 不通过，停止该模型扩大实验矩阵，保留负载作控制或记录淘汰原因；不要因为三层中有一个失败就把其他模型也停掉。G3 证据不足时可以保留待验证架构假设，不升级 G4。若已有可信 Chiplet 模型，允许用相同 IR 做正式 G4，否则仅做 proxy 并写清目标架构 pending。不得将模型输出或假设数据写成 H100 实测。

## 5. 必须交付的文件与图

建议结构（沿用现有工程约定时保持可追溯）：

```
wm_h100_phase0/
  platform/                       # 系统信息、标定、权限
  deployment/<bmk>/                # commit、env lock、命令、日志、patch、checkpoint/data manifest
  protocol_frozen.json             # pilot 后冻结；阈值、质量门槛、采样/holdout、预算、主指标
  runs/<bmk>/<run_id>/              # config、input id、seed、stdout、outputs、timing、质量
    logical_ir/                   # 按 IR_CONTRACT.md
    h100_observations/            # 独立物理记录、nsys/ncu 原始文件与 CSV
  analysis/<bmk>/                  # G1~G4 汇总、绘图脚本、统计、gate.json
  figures/                        # SVG/PDF/PNG + plot input CSV
  budget.csv
  BENCHMARK_DECISION.csv
  PHASE0_REPORT.md
  SHA256SUMS
```

`BENCHMARK_DECISION.csv` 至少含 bmk、主层、deployment_status、G1/G2/G3/G4、G3 evidence_kind、G4 screen_status、core_decision、主效应和 CI、质量结果、限制、下一步；未测用 null/NA（带原因），不填 0。`gate.json` 按模板保存并关联实际证据路径/hash、全部样本清单、分母、置信区间、统计方法、失败说明。

三张图（跨模型可各一行或分别画）：
- Fig1：自然动态分布与实际事件时间线。L1 重规划率/间隔；L2 每 step 执行/跳过及复用路径；L3 Agent/Token/真实边/shape。标注完整样本分布。
- Fig2：时间、逻辑 FLOPs、逻辑读写、H100 HBM read/write、计算/访存敏感性；同单位图或归一化分别画。Roofline 用正确精度的峰值/实测服务上限和同口径 FLOPs/bytes，注明 kernel/阶段/端到端，不用逻辑 bytes 冒充 HBM。
- Fig3：资源干预曲线（实际 H100）与 DSE proxy/正式候选曲线（若有，分面且标注来源）。若 G4 未做，图不留假曲线；在报告中给出待补条件。

最终报告回答：真实动态性来自哪里？是否硬件无关？有多普遍？它是否改变有效计算/访存及时间，而不是只改变总量？什么资源确实构成瓶颈？有没有设计排序/损失证据？各结论的适用边界？优先建议保留/降级/替换哪个 benchmark？必须报告未通过和未完成的 Gate，不以部署完成替代准入通过。所有图表引用 raw 数据与可复现脚本；不能只输出人工撰写的总结。
