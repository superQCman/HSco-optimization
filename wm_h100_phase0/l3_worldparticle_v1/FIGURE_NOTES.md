# WorldParticle 图表与解释

### FigL3-a · 固定形状下的真实邻接变化

左、中为三个正式权重验证场景，每场景从第 0 和 300 帧分别闭环 20 步。颜色对应起始帧，线型对应场景。曲线记录实际送入 Open3D 的有效邻接。后段边界边显著增多，流体–流体边反向减少，固定阶段的场景间差异小。右图展示六层实际合并，三场景各步都由 7,020 粒子 Token 到 109 个 Super Token。 [图](figures/FigL3-a.svg) · [绘图表](plot_inputs/step_attributes.csv) · [真实依赖图](figures/ExecutionGraph.svg)

### FigL3-b · 分类型计算、逻辑字节和实际 HBM

A、B 为每个自然阶段三个场景的中位数，横轴对数。A 只计明确覆盖的算术，主项为 Attention 与稠密矩阵乘。B 累计已记录的算子接口字节。C 对场景 66 两条闭环的第 5 个预测步，分别测得流体与边界连续卷积核心的物理 HBM 读写，每组两个匹配 CUDA 核。D 展示三个场景的真实 E 增减。C 的范围为局部卷积核心，其余算子的设备物理字节未测。 [图](figures/FigL3-b.svg) · [需求表](plot_inputs/demand_by_operator_family.csv) · [局部物理计数](plot_inputs/hbm_matched_conv_cores.csv)

### FigL3-c · 完整 rollout 和真实执行阶段

A 点为三次 T0 的中位数，线为最小–最大技术重复范围。B 为场景 66 两窗各阶段 GPU kernel 忙时，边界及卷积是局部特征的子范围，各行可重叠。C 取固定第 5 个预测步按 CPU NVTX 步起点对齐，展示实际 CPU 标记范围和 GPU 在该时间段内的核活动。设备行可包含上一预测步已提交的尾部核。 [图](figures/FigL3-c.svg) · [阶段记录](analysis/timeline_steps.csv) · [GPU 时间线](analysis/timeline_gpu_events.csv) · [T0 明细](measurements.csv)

### FigL3-d · 整体资源交互

边界阶段在完整捕获中最多占 2.64%，低于进入资源干预的 10% 重要性门槛。保留缺测说明，正式高低组交互和区间为空。 [图位说明](figures/FigL3-d.md)

### FigL3-e · Shape 和边数的信息保留

A 对比固定代表、实际 Shape 和加入两类真实 E 的覆盖内重建误差。加入边数重建了边数与通道乘加项。B 显示每个场景在早晚窗候选中最接近的同 Shape 步对。相对差以两值均值为分母，绿色带为 2% 匹配门槛。两类边数均满足门槛的配对为 0，细粒度邻域属性的独立性能价值仍待验证。 [图](figures/FigL3-e.svg) · [重建明细](plot_inputs/shape_reconstruction.csv) · [匹配台账](plot_inputs/fine_grain_match_ledger.csv)
