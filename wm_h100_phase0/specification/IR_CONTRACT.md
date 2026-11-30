# 统一三层计算图采集数据契约（Phase0，v1）

目标：不同 benchmark 输出相同语义的逻辑 trace，并可供后续硬件模型重放；不要求本轮实现通用编译器或完整功能仿真器。JSONL/CSV/Parquet 均可，推荐 JSONL，必须提供 schema/version、读写脚本、manifest 与字段字典。不能提取的字段填 null 与原因；不把推测当事实。大型 trace 可压缩，保留原始采集和可追溯聚合；不导出模型权重、完整私有数据或密钥。

## 1. 两份独立数据

`logical_ir/`：输入驱动的逻辑任务图、逻辑算子图、参数化资源需求、数据对象及可见事件。禁止作为固有 workload 特征写入 SM occupancy、L2/DRAM 命中、物理地址、GPU clock、实际 D2D bytes、执行延迟、参考硬件墙钟释放时间。

`h100_observations/`：真实测量，包括时间戳、SM/CPU/GPU 活动、GPU kernel/fusion/backend、指令/物理流量/内存分配、物理位置、温度、频率、H2D/D2H 等。通过 run_id/task_id/op_id/step_id/NVTX/correlation 连接逻辑 IR；一对多或多对一用关联表，不能强行逐 op 对齐 GPU kernel。逻辑图生成若只能从另一 backend 采集，须记录来源及语义匹配验证。

## 2. 最小表结构

所有记录需 schema_version、bmk、run_id（文件级 manifest 中声明也可）。

| 表 | 关键字段 | 要求 |
|---|---|---|
| manifest.json | schema_version, run_id, bmk, code_sha, patch_sha, checkpoint_sha256, config_sha256, input_id, dataset_split, seed, logical_config, capture_mode, coverage, quality_status | 逻辑配置含 dtype/算法阈值/步骤，不含目标硬件峰值；记录随机性来源、复现身份 |
| tasks.jsonl | task_id, parent_task_id, task_type, logical_step, instance_index, input_refs, output_refs, op_template_id, status, visibility_event_id | L1：应用实际可管理的 task；不能为每条 batch sample 虚构任务；取消任务保留状态 |
| task_edges.jsonl | src_task, dst_task, edge_kind, data_ref, visibility_event_id | 数据依赖、控制依赖或资源顺序约束区分；观察到的时间先后不是依赖 |
| operators.jsonl | op_id, task_id, op_type, template_id, attrs, input_refs, output_refs, shape_in, shape_out, dtype, logical_flops, logical_read_bytes, logical_write_bytes, demand_model_id, access_descriptor, unknown_reason, visibility_event_id | L2+L3：逻辑 op 在固定 IR 层；采用 tensor 数学语义，保留 alias/view 与 sparse 语义，标实际执行和潜在候选区别；FMA=2 |
| op_edges.jsonl | src_op, dst_op, edge_kind, data_ref, visibility_event_id | 只写真实依赖，若未知标 partial；跨任务数据通过对象与 task edge 表达 |
| objects.jsonl | data_id, version, logical_bytes, shape, dtype, layout_if_semantic, storage_alias_id, producer_ref, consumer_refs, create_event, last_known_use_event, release_event | ID 由逻辑生成/版本确定，不用指针值当跨平台 ID；同一对象多个消费者不可重复计入唯一驻留大小；生命周期边界以逻辑可见性区分实际 release 和最后已观察使用 |
| events.jsonl | event_id, event_type, logical_step, entity_ref, causal_predecessors, revealed_fields, decision_ref, payload | 事件：create, reveal_dependency, resolve_branch, ready, complete, cancel, data_create/use/release；只记录真实逻辑因果顺序；观测中的物理 timestamp 在 H100 表。记录候选任务与实际生成任务区别 |
| decisions.jsonl | decision_id, event_id, layer, trigger, selected_path, input_refs, logical_score, logical_threshold, reason, hw_feedback_flag, boundary | 如 replan/reuse、feature reuse/recompute、有效邻域变化；保留初始化/强制步标识，明确与容量/时钟反馈区别；无标量分数则 null |
| metrics.jsonl | scope_id, metric, value, unit, source_kind, formula_version, coverage, missing_reason | 逻辑量与物理量分库存放；source_kind 为 analytic_logical、measured_h100、estimated_h100、predicted_target 等；估计非实测 |

若任务/算子级对象存在 in-place 修改，使用新 version 和必要 RAW/WAR/WAW 依赖；若框架提供的逻辑 layout 随 backend 变化，标记该字段的适用域。循环按真实执行实例展开，模板可单独存 `templates.jsonl`；不需把未来所有节点提前列出。

## 3. 逻辑数据量与实际数据量

同一个对象的语义读取量 != 每级存储器传输量 != 活跃驻留容量。例：一个算子逻辑上读取对象 d:v3 的 16 MiB；后续消费者共用该对象；有可能 H100 L2/HBM 来回访问多次，也可能不需要 HBM。逻辑 IR 只描述读写对象和逻辑字节、可用复用信息，不由 H100 结果确定目标架构的物理流量。GEMM 理想读写量是明确假设下的逻辑访问模型；不把它当实际 DRAM 上下界。若无法得到算子访问序列，只报告对象级依赖/逻辑 footprint，不声称已得到准确 reuse distance。

## 4. 三个 benchmark 的最小逻辑事件

### L1
`observe → encode/monitor → resolve(replan|reuse) → [create planner task if replan] → action → env step → observe ...`
记录真正被调用的 planner，状态、候选轨迹、计划版本及耗尽原因。逻辑 step 不是 H100 时间；固定 horizon / policy / seed 是控制条件。对于状态受时间影响的环境，标 `hw_feedback_flag=true`，不能当固定图重放。

### L2
`denoise_step → probe_blocks → resolve(feature_reuse|feature_recompute) → actual ops → update logical feature object → next step`
实际执行图只含真正执行节点；被跳过的候选 Block IDs 另存在 decision 中；不得将其计入 FLOPs。每步同一语义下记录近似/插值等真实 op 和历史对象引用。分支判断若显式查询物理显存或 wall clock，标为 HW-feedback。软件缓存对象在 DRAM/SRAM 的位置由目标硬件 evaluator 决定。

### L3
`scene/step → graph construction → attention/decoder → rollout result`。
邻接边/agent/token 是输入数据，不默认等于 task/op DAG 边。索引描述保留有效 edge count、degree 分布、实际执行 shape、padding/mask 与稀疏/dense 方式；如果可用，保存必要的去标识索引或哈希，数据共享遵循许可证。Tensor shape 不变而访问索引改变，可归为 L3 访问模式变化。

## 5. 最小验收检查（Codex 实现或复用）

- 唯一 task/op/event ID；所有引用存在，或明确 external/unknown；边方向正确，已展开的真实依赖图无环（循环由新实例表达）。不能从 CPU/GPU 顺序随意补边。
- 所有逻辑输入有生产者或外部声明；版本与对象生命周期一致；alias 对唯一驻留容量不重复累计。未来消费者在其 reveal 前不能提供给在线调度器。
- 分支、shape、FLOPs、读取量与实际执行一致，未支持算子不是 0；记录实际 coverage。
- 从逻辑 trace 自动复算每个主动态变量，与独立 wrapper 计数核对；差异写报告。
- 生成 stable logical signature：基于稳定任务/算子实例顺序、逻辑依赖、分支、shape/dtype、对象版本映射；排除 run_id、物理地址、时长、硬件计数和随机文件名。存在数值非确定性时保存差异路径，不强制相同。
- 对比同一输入/seed 无插桩、轻量、重型 trace 的输出和分支日志；目标硬件资源干预后比较签名，若不一致标注 HW-feedback/precision/nondeterminism，不静默过滤。
- 逻辑事件的可见顺序可以用于 trace replay；重新计算目标硬件的 ready/submit/start/finish 和资源队列。真实运行的绝对时间、排队、缓存命中均不能直接移植。对于离线拥有完整样本、在线只见 partial graph 的实验，必须实现 reveal gating，严禁用未暴露节点作调度特征。

交付 `ir_validation.json`、schema、检查脚本、至少每模型一份去除无关大张量的可读样本及全量 IR/压缩 trace 的清单。若部分 graph extraction 不足，记录支持层、opaque 节点及覆盖，不声称任意 WM 已自动完整接入。
