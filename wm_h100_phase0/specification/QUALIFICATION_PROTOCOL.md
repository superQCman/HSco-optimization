# 统一准入、采集与统计协议（G1–G4）

## 0. 验收层级与冻结规则

所有数字阈值是本轮建议的工程筛选标准，不是论文已知结论或公认标准。先用独立 pilot 验证可执行性并冻结主指标、阈值、质量口径、分层、匹配条件、版本、资源干预、train/validation/test 划分。正式样本不得用于调参。若确需修订协议，保留原版/理由，另开批次和未见测试集，不在原正式结果上改阈值。

`pass` = 达到预注册门槛且证据可复查；`fail` = 有效实验不满足；`inconclusive` = 有数据但统计/归因不足；`blocked` = 权限、依赖、模型或计数器等先决条件缺失；`pending` = 后续阶段尚未进行；`not_applicable` 仅用于非主指标的子项，不能用于绕过整个 Gate。另有 `partial` 用于部署/采样未完成的总体状态，不等同通过。阈值附近或效应 CI 无法排除零：inconclusive，不做正结论。

样本划分：pilot 独立；正式数据按 episode/scene/video ID 分组，建议 60/20/20 分为 DSE/标定训练、验证、独立测试；同一 episode 的 step、同一视频的 seed/repeats、同一交通场景的窗口不得跨组。正式自然动态性与 H100 characterization 可以汇总所有冻结样本（不据此调整 DSE 模型）；G4 test 只用于最终一次决策评价。小样本导致 test 不足则 G4 pending/inconclusive；补充独立样本而非复用 test。

质量是所有 Gate 的前置条件，不单设第五道 Gate。真实 workload 输出必须有效；比较近似算法和原始算法时，固定质量门槛且报告质量–性能权衡。建议 L1 按论文使用每任务归一化回报，预先定义合法归一化参考，默认允许绝对下降不超过 0.05（若尺度为 [0,1]；否则明确等价口径），同时报告原始 reward、成功率、步数；不要用负 reward 的百分比。L2 优先官方质量/物理一致性评分，若使用 [0,1] overall，建议绝对下降不超过 0.02，另报关键子项；无参考的相似度只能作诊断，缺正式或可信替代质量指标时 `quality_status=inconclusive`，不得宣称质量等价或核心通过。L3 使用合法 checkpoint 和评估协议，检查轨迹有效性及可得的官方质量指标；不同场景不是相同答案，干预/重放应保持固定 seed 下功能语义。若 score 不可得则标记边界，不把仅能运行的 demo 作为完整验收。对固定算法内部不同自然状态的比较，不要求输入内容质量指标相等，但必须排除坏输出、失败/提前结束冒充加速。失败样本全部保留。

## G1 | 真实动态性与硬件无关性

### 设计

每个模型的固定 adaptive/native 配置内部进行自然输入/状态变化，不能依靠开关两个方法、手动改阈值/候选数/Batch/去噪步数或人为制造硬件 miss 得到 G1。受控扰动、强制分支、固定/自适应方法对照分别标识，不混入自然分布。

- L1：每 episode 有效 env step 数、replan/reuse 数与比例、间隔分布、真实任务事件序列；按任务分层、固定步长窗口补充；有相同调用数但不同时间分布样本时报告。不把批内样本算作可调度任务。
- L2：固定 shape/step schedule 的实际 Block/op 路径、跳过数量、历史逻辑对象；排除固定 warmup/final 强制步混淆，在同一 step index 或相同阶段跨场景比较。Feature reuse 不是硬件 cache hit。
- L3：固定 op 模板、模型与仿真长度，实际 shape/有效边/索引/访问规模；记录 padding 前后、真实 kernel 执行规模。仅 mask 值变化而没有改变实际工作量不是强 L3 证据；若访问索引变化但工作量相同，可研究局部性，不能宣称计算量变化。

### 通过规则

同时满足：
1. 官方代码或可审核复现的真实任务正常执行，质量前置检查通过；完整样本及逻辑 IR 能重构主动态变量，逻辑依赖/对象版本可审计。
2. 至少一种主动态现象达到：正值数量类指标 P90/P10 >=1.5（按独立样本或每样本预定聚合指标；P10=0 则报告零比例与分位差，不除以 0，改用预先冻结的两类路径规则）；或两类实际执行路径各至少占适用观测的 10%，各出现于至少 3 个独立样本，并在匹配步/固定参数下有真实结构差异。对 L1/L2 还需报告跨请求/跨 step 的变异，不能把每个请求固定出现相同次数的预定 schedule 当成输入驱动动态性。对 L3 的索引局部性主假设可提前选有效边数或逻辑复用/访问特征为主指标并解释。若只有少量极端输入，报告 tail-only，不通过本轮强动态门槛。
3. 审计分支输入：逻辑状态/数据/固定算法配置 vs 设备容量、计时、硬件 cache/调度反馈；记录 dtype、backend、随机种子。至少 3 个代表输入在同一 H100 配置重复验证逻辑路径/依赖签名（允许有记录的随机性或浮点误差）。若已有合法资源扰动，比较相同输入/随机种子下逻辑签名；若只有单硬件，静态审计+重复是条件性 HW-neutral 证据，不能宣称跨硬件已实证。依赖容量/时限的分支另标 HW-feedback，不用于纯软件 G1。禁止强制记录图后宣称自然路径跨平台一定相同。

输出：`g1_dynamic.csv`、`g1_path_distribution.csv`、`g1_independence.md`、完整 IR/样本及质量证据。

## G2 | 实际性能及计算/访存影响

### 设计

三种采集模式必须分开，以同一输入/种子/配置/逻辑路径 ID 对齐：
- T0 无重型 profiler：正式端到端与阶段计时，必要轻量事件标记，另有完全无插桩对照；至少2次或按实际稳定性增加 warmup，完整 episode/video/rollout 重置逻辑状态。正式样本默认重复3次，关键短阶段用 CUDA event + 合法同步边界；CPU wall clock 包括 GPU 完成等待。不能逐 op 强制同步改变主计时。记录 cold 初始化、加载/编译、预处理、推理、后处理各边界，主指标为服务态 E2E（含实际应用流程，不含一次性安装/下载/加载，另报冷启动）。不加总有重叠的 GPU kernel 或 CPU span 作为 E2E；报告 GPU busy union/critical path 与 CPU wall/thread CPU time 的区别。
- T1 逻辑 trace + Nsight Systems：任务/算子/shape、NVTX ID、CUDA kernels、copy、CPU/GPU 时间线、同步/队列。使用实际支持的 trace 选项，例 `nsys profile --trace=cuda,nvtx,osrt -o <run> <command>`；用 `nsys stats --help` 获取报告导出选项。不改变原本的并发和 batching。逻辑图在编译/fusion 前的固定边界提取；若关闭编译或更换 backend 才能提图，必须单独标记并用语义签名/输出验证，不混为默认性能路径。
- T2 Nsight Compute：每模型选 6 个正式代表输入（按冻结低/中/高组各2，若无分层用固定随机法），每类关键路径选固定可审计 NVTX 范围/kernel 族与 shape，目标覆盖 >=80% 所选阶段的 GPU busy 贡献或明确未覆盖的比例。至少每个代表组有两个独立样本、2次可复查测量（成本高时按预算缩减并标 partial）。如时间允许增加全范围 DRAM 计数。不要直接 `--set full` 跑全部视频/episode。记录 profiler 版本、metric 名称/单位/原始值/replay pass、kernel correlation ID、实际 cache control/clock control；先 `ncu --query-metrics`/`--list-sections` 验证支持。候选 DRAM metrics `dram__bytes_read.sum`, `dram__bytes_write.sum`；必要时使用文档明确可转换的 sector counters 并核对单位，不支持记 NA。典型 sections `SpeedOfLight` / `MemoryWorkloadAnalysis` / 对应精度的 Roofline（按版本列出的 section 确定）。不能用 profiler 的时长代替无 profiler 时长。

NCU 默认 kernel replay 可能清硬件 cache、串行 kernel、改变时钟/数据生命周期；对于复用/跨步状态，若可行采用 `--replay-mode application --cache-control none` 并保证同路径重复，或可用的 range replay；若不能保证分支和缓存行为，明确该 DRAM 数据是受控/局部样本，不当作自然 E2E traffic。不要清理 WorldCache 软件缓存以获得 profiler 数据。主时钟如由管理方固定，按文档使用 `--clock-control none` 等保持一致；权限不足仅记录实际时钟和温度。不能通过 profiler 开销统一减去估计值。

逻辑 FLOPs：使用按实际算子 shape 的解析式及版本化算子模型库，FMA=2 FLOPs，注明算法复杂度、精度、是否包含 sparse 实际边数；PyTorch profiler `with_flops` 只覆盖部分 MM/Conv 等，不能将缺失 op 当 0。报告未知 op/opaque scope、按动态路径和 kernel 时间覆盖率；目标关键 GPU 阶段模型覆盖 >=90% GPU busy 贡献，且遗漏部分不太可能反转效应（否则 inconclusive）。逻辑 reads/writes、对象容量、分配峰值与 HBM read/write 分开。FLOPs/实际 HBM bytes 的 Roofline 需同一阶段、同口径、有对应 Tensor Core 或标量精度上限。必要时分核绘制，CPU/launch-bound 不强判为 memory-bound。GPU 计数不代表 CPU DRAM 流量；CPU 若有 perf/uncore 合法权限则单列实测，否则报告逻辑访问、CPU time/可用计数，标缺失。

### 通过规则

主比较是固定 adaptive/native 策略下的自然动态状态（按预定 step/场景/任务匹配）；原始 vs 自适应是附加的机制验证、不能替代 G1/G2 主对比。默认要求：
- 一个有意义的阶段时长或完整服务态 E2E 的相对差异 >=10%；若只在阶段成立，该阶段应占基线 E2E >=10% 或能证明位于关键路径，报告其端到端效应，不以 tiny kernel 的大倍数夸大意义。
- 同一对照的逻辑 FLOPs/工作量或实际 HBM traffic 差异 >=20%；两者都需报告（逻辑数据读写也报告），分别给出方向、比值和覆盖率。若 HBM 权限缺失，只能记录逻辑访存与已支持的性能影响，G2 核心准入标 inconclusive/blocked（不是证实实际访存）。若是 CPU 主导且无法计 CPU DRAM，明确 GPU 侧范围；不得把 GPU HBM 当全系统 traffic。
- 效应在重复及独立样本上可复查，置信区间排除零；质量前置门槛成立；解释是调用数、路径、shape/访问模式还是 I/O、温度、launch、提前结束等因素。如果结构效应未隔离，则只声称相关性或总工作量变化，不声称因果已证明。
- 额外必须计算计算/访存比例（FLOPs/逻辑字节和可测 HBM AI，按 scope），报告是否只同比例缩放；这一项不强求 G2 改变比例，是否改变瓶颈由 G3 判定。

输出：`g2_timing.csv`、`g2_demand.csv`、`g2_hbm.csv`、`g2_coverage.csv`、`g2_overhead.csv`、`g2_quality.csv`、roofline 数据及原始 trace/报告。外推 HBM 总量需标估计和误差，不能把局部计数直接当全请求计数。

## G3 | 硬件敏感性：先实证，再做反事实建模

### H100 上允许的实测干预

选择 1–2 个与主假设相关的轴，不要为了制造瓶颈而扩展很多参数。至少有基线与一个经验证的资源变化配置，条件允许做三档。先用 GEMM/streaming bandwidth/CPU 小型实际微基准核验服务能力，而非以名义频率替代能力：
- L1：在自己的已分配 cpuset 内限制可用 CPU 核数/affinity，固定 thread pool 配置及数值语义，区分单核串行、线程池和 GPU host launch；不能减少其他用户 CPU 资源。GPU SM clock 只在管理员已经授权且支持时修改。
- L2/L3：经授权的 GPU graphics/SM clock 对照，核验有效算力、实际时钟、HBM bandwidth、温度和功率；对现有已授权 GPU 分区可做组合资源变化对照，但 MIG 同时改变 SM、cache、带宽及容量，不能当独立计算/存储轴，也不能当等面积芯粒配置。默认不创建/修改 MIG、不调 MPS、不引入无意义 co-run 流量。若现有合法工作负载竞争实验只可作为扩展，不能将竞争冒充独立物理带宽轴。
- Hopper H100 的 `nvidia-smi -lmc` 不能做即时显存频率扫描；官方 `-lmcd` 为下一次初始化生效并需管理员权限。本轮禁止卸载驱动/重启改变 HBM。不能把功率限制当独立计算资源，除非明确报告其耦合并验证。
- 无硬件调频权限时：可做合法 CPU 干预、已配置且同平台的资源分区，或保留 profiling + 解析反事实。Roofline、利用率、stall 或数学计算 alone 是瓶颈假设，不是 G3 真机干预通过。记录 `screen_only` 或 inconclusive。

选择同一逻辑工作/输入、同一 seed、同一算法配置，做基线/资源受限配对（推荐随机 AB/BA 顺序）；优先运行每层自然状态各 >=5 独立输入、每配置 >=3 次，按实际预算。记录逻辑签名和质量；若干预改变真实分支，分开报告反馈型实验，不把变化都归因于资源服务。可以对捕获的合法逻辑子图/数据状态做固定路径 replay 作为隔离实验，但不替代完整应用。若干预只影响频率而同时改变多项服务能力，报告联合响应，不冒称单一资源因果。

定义状态 s 的相对减速：

`slowdown(s) = median(T_limited(s) / T_base(s) - 1)`（先按独立输入配对，再按状态聚合）；
`delta_sensitivity = slowdown(s_high) - slowdown(s_low)`。

独立轴建议校验目标服务能力变化 >=20%，其他主服务轴变化 <=10% 或有独立测量支持的多变量分解；实际不满足则报告联合干预。高/低状态基于预先冻结的软件变量，不以测得的 latency 选组。按独立样本 bootstrap 置信区间，报告效应方向、时间占比、关键路径和实际资源指标。最好采用至少一组匹配的相近总工作量案例，不能匹配则明确总规模与结构可能同时变化。

### 通过规则

真实有效的受控资源干预、逻辑语义一致且不同动态状态间的 `|delta_sensitivity| >= 0.10`（10个百分点），95% CI 排除 0，并有计算/访存/调度事件等支持相应机理；至少一个独立可解释的轴满足。G3 pass 仅限已证明的资源轴。若只有耦合资源干预，则可记 `evidence_kind=joint_perturbation` 和 screen/inconclusive，不能据此证明具体 SRAM/HBM 轴。对未测设计轴留待模型验证。H100 不可直接改变物理 Chiplet 数/拓扑/SRAM 容量。所有改变必须在已有授权范围，恢复原状态并核验。

输出：`g3_calibration.csv`、`g3_intervention.csv`、`g3_sensitivity.csv`、`g3_limits.md`、实际时钟/CPU cpuset/配置记录及校验结果。

## G4 | DSE 决策价值（代理初筛 != 正式 DSE）

### 优先级与可行边界

若 G1/G2 通过、G3 尚不具备独立资源干预，可设计候选模型，但不得声明核心 DSE Gate 通过。只有单 H100 不能直接验证不同物理 Chiplet 设计。禁止为获得正结果任意指定面积/功耗、将 H100 实测 DRAM bytes 固定外推为所有硬件的 traffic，或生成假架构性能数据。

路径 A（若现有可信模型）：复用现有面积/功耗/存储/互连建模及经过验证的详细 evaluator；锁定同一候选集、软件动作、约束与搜索预算。对未来硬件变化导致的任务生成反馈不做无依据外推，固定逻辑 replay 的假设写明。正式架构选型采用可追溯的物理面积、功率、存储容量约束及各设计点的成本来源；不同模型均优化同一目标。目标默认服务态平均 E2E latency（质量门槛固定），有真实 SLO 可另报 goodput；不要跨任务直接按原始毫秒混加，跨模型若需联合另定义权重/归一化目标。

路径 B（默认，若无现有模型）：只做有限的 H100 标定 proxy；不开发完整 DSE。以逻辑 op/data graph、CPU/GPU 服务、计算/带宽/容量服务参数建立最小 analytical 或 hybrid 预测器，标定 H100 算子族及测得的资源干预。至少使用独立 validation/test 检验真实 H100 资源对照，分别报告误差分布、排序正确率、覆盖。计算、带宽、容量的假设轴仅扫描有证据或明确条件的范围；必须重算数据放置/流量（若不能重算存储，则禁做 SRAM/D2D 结论；固定 H100 traffic 只能做 H100 局部 sensitivity）。没有面积模型则可使用 `normalized_resource_proxy`，清楚说明不是等面积/等功耗。不能建立可信模型时不画性能曲线，交付缺失数据/后续接口与 `pending/blocked`。

### 公平对照

- S0：代表性静态单图，代表性规则在 train 冻结；总 workload 规模/场景权重使用相同数据口径，不能故意用异常样本。
- S1：更强的阶段/算子类型/shape 分布加权或聚合，保留同一批 train 样本的工作量和频率统计；明确忽略哪些跨阶段状态或依赖。
- S2：完整真实逻辑图 trace replay，按训练集样本权重；重放的是逻辑依赖与状态，不是 H100 原始开始/结束时刻；如果评价在线映射，只在原始可见事件发生时暴露后继，不偷看最终图。
- P（可选）：三层参数化图生成器/压缩描述。若已有实现，则用相同数据、预算与信息范围和 S2 比较；本轮不要求开发。如果 S2 已足够，不宣称三层生成器具有额外收益。

每种方法使用同一可行设计候选集、同一评价模型（除所测试的负载抽象外）、同一映射/优化器能力、同一目标和质量约束。用 train 选择设计，validation 校准，独立 test 通过相同可信 evaluator 评价所有选出的设计。不要让静态方法只能用弱启发式、动态方法拥有更多硬件资源或未来信息。

对每模型分别报告：
`A_static = argmin_A J_S1_train(A)`（S0 为辅助）
`A_trace = argmin_A J_S2_train(A)`
`regret = (J_test(A_static) - J_test(A_trace)) / J_test(A_trace)`

若 J 为需最大化的 goodput 则用方向正确的相对损失，并冻结目标。A_trace 不一定为真实最优；此处是相对于 trace-driven 设计的实测/仿真损失，不叫全局 oracle regret。若预算允许，在小候选集穷举 test oracle 仅作离线分析，不能用其选设计再算 test 增益。不能强求静态输；相同最优架构或损失小于阈值即为有意义负结果。

### 正式通过标准

- 有可信目标架构 evaluator/成本约束及适用域验证，两个设计同预算且可执行。
- 独立测试的 `regret >= 0.05`，95% CI 下界 >0，差异超过基于验证误差与测量噪声传播的候选比较不确定性（报告区间；如排名区间重叠、最坏可信扰动能逆转排序，则 inconclusive）。至少 S1 为比较对象，不能只赢弱 S0。
- 解释损失由哪些动态状态、数据依赖或时序造成；报告 S2 强基线与未来 P 的关系，若没有 P，不宣称新模型已优于现有 trace-driven DSE。

路径 B 仅保存 `g4_screen_status`（pass/fail/inconclusive/blocked/pending），阈值可同上，但必须标 `proxy_only`；正式 `G4` 仍 pending/blocked，不因 proxy pass 自动升级。若路径 A 可信 evaluator 已就绪才可能 G4 pass。H100 实测、H100 校准模型预测、目标架构预测三个来源在所有表图中分开。

输出：`g4_design_space.csv`、`g4_predictions.csv`、`g4_selected_designs.csv`、`g4_holdout.csv`、`g4_validation.md`，或 `G4_NOT_ESTABLISHED.md`。所有无法满足的预算、模型、权限和验证缺口列清。

## 通用统计与证据质量

- 正式样本按独立 episode/video/scene 计算分布、P10/P50/P90、样本量、效应与 95% CI；同一输入多次重复先汇总（保留原值），同一请求的多个 step 不作独立样本。建议分任务/场景 cluster bootstrap 10000 次固定 seed；样本不足不宣称显著。配对方法按 input ID/seed 对齐；自然高低组不强行配对，可按预定义分层/匹配变量调整，报告匹配前后覆盖及混杂因素。
- 时间比较按实际完成逻辑单位（episode/固定 horizon/完整 video/step）统一；报告总完成量和 quality，固定原始数据筛选规则。热机/随机执行顺序、失败/OOM/慢样本及排除原因全部保留。观察到频率/温度漂移或其他进程干扰则标记、成对补测；禁止删除不利样本。
- 插桩开销至少每模型 3 代表输入，无插桩/轻量事件/重型 trace 配对。比较路径签名、结果质量和时间；若轻量观测改变路径/时间超过预先冻结的可接受限（建议5%），正式时间采用无插桩运行，逻辑 trace 单独收集；无法对齐则标不确定。重型 ncu 不参与 E2E 时间比较。
- 计数或模型字段缺失使用 null+reason，不以 0 替代。存储单位统一 byte，时间统一 ns/us/ms 并显式标记，FLOPs 定义明确。证据关联到 run ID、commit、配置、输入、工具版本、逻辑 signature、原始文件哈希。

## 最终 benchmark 决策

| 状态 | 要求 | 下一步 |
|---|---|---|
| qualified_core | G1–G4 全 pass + 质量/部署有效 | 可作为正式 DSE Motivation 主负载 |
| ready_for_DSE | G1–G3 pass，G4 pending/blocked/inconclusive | 已证实动态性和硬件敏感性，待目标架构验证 |
| characterization_only | G1/G2 pass，G3/G4 未确立 | 用于负载分析或框架覆盖 |
| control_only | 动态性弱或资源比例基本固定且干预无明显差异 | 静态/低动态性对照 |
| replace_or_blocked | 部署/质量/G1 无法成立，或数据权限不足 | 给出原因与最小替代路径 |

G4 proxy pass 不等于 qualified_core。若 G4 已有效测得 fail，则保留 negative evidence，可降级至 characterization/control，不能写为仅待验证。最终不要强行保证三个 benchmark 都通过。宁可明确哪些论点不成立，也不以人造分支、随机权重、人工负载和虚拟硬件正结果替代真实证据。
