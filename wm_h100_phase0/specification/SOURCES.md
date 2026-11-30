# 公开来源与核实边界（2026-11-24）

本文件为执行入口及技术依据，不是本轮实验结果。Codex 应在实际部署时锁定版本、记录仓库 SHA/文档内容及访问情况；不可用的链接或权重需如实报告。

## L1
- TD-MPC2 官方代码与 checkpoint/evaluation 入口：https://github.com/nicklashansen/tdmpc2 。README 提供单/多任务模型尺寸与 `evaluate.py` 示例。
- AdaReP 论文：https://arxiv.org/abs/2606.23079 ；正文/算法：https://arxiv.org/html/2606.23079 。Section 4、附录 0.B.2 描述自适应重规划；作者在 TD-MPC2/30 个 DMControl 任务上报告平均模型评估次数下降54.5%、墙钟下降50.3%。这不是本平台目标或已测结果；未确认官方实现仓库。

## L2
- WorldCache 作者仓库：https://github.com/umair1221/WorldCache ；论文：https://arxiv.org/abs/2603.22286 。README 提供 Cosmos 2B/14B 入口、参数、质量评估结果与环境配置；先采用 I2W 和 2B，核对实际参数及 checkpoint 可得性。Table 2 的作者报告不可直接当 H100 预期值。特征缓存是软件复用，不是硬件缓存命中。
- Cosmos 官方代码：https://github.com/nvidia-cosmos/cosmos-predict2.5 ；setup：https://github.com/nvidia-cosmos/cosmos-predict2.5/blob/main/docs/setup.md 。驱动、系统、CUDA 版本与实际 checkout 交叉核对。

## L3
- SMART 官方代码：https://github.com/rainmaker22/SMART ；论文：https://arxiv.org/abs/2405.15677 。README 提供数据预处理与评估命令；预训练模型段落仍使用计划发布表述，现场验证正式权重而非假定可得。
- ProSim 官方后备：https://github.com/Ariostgx/ProSim 。README 提供 demo checkpoint 和数据下载，文本 prompting demo 需要 Llama3-8B-Instruct；正式场景覆盖、无 LLM 路径和许可均需核验。

## H100 与工具
- NVIDIA Nsight Compute Profiling Guide：https://docs.nvidia.com/nsight-compute/ProfilingGuide/ 。说明 replay、clock/cache control、DRAM/roofline 指标及 profiling overhead。
- NVIDIA nvidia-smi：https://docs.nvidia.com/deploy/nvidia-smi/ 。Hopper 不支持常规即时 `-lmc`；deferred 锁显存频率需下次设备初始化和管理权限。GPU clock lock 需 root，未经授权不得操作。
- NVIDIA Nsight Systems 用户指南：https://docs.nvidia.com/nsight-systems/UserGuide/ 。核对本地版本支持的 trace/导出选项。
- PyTorch Profiler：https://docs.pytorch.org/docs/stable/profiler.html 。`with_flops` 仅部分算子，shape/stack tracing 有开销，须与正式时间分开。

所有引用为公开源中已有的机制/接口事实；具体门槛、样本量、预算、硬件轴是本任务拟定的筛选计划，而非论文规定或 H100 实测结果。
