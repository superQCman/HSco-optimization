# P0 环境与资产审计

- 当前主机为 x86-64 Xeon Platinum 8160。默认进程的 NVIDIA 查询失败，经当前主机设备直连后核实两张 H100 PCIe。单步烟测实际只用了 GPU 0。PyTorch 2.7.1＋CUDA 12.8、dm_control 1.0.16、MuJoCo 3.1.2，来自已有镜像与现有环境。允许写入的挂载为本次运行目录。详见 [环境探测](raw/P0/host_audit.log)、[直连](raw/P0/direct_gpu_probe.log)、[烟测](raw/P0/td_gpu_one_action.log)。
- 任务工作区缺少可用 Git 元数据，根目录和历史工程的 Git 查询均失败。未提交更改的差异无法复原。上游声明版本、现有 AdaReP 补丁、锁定环境、运行过的源文件和权重由 [manifest](manifest.json) 与 [输入哈希](environment/td_source.sha256) 固定。
- 现有 CPU/GPU 日志和 H100 微基准有原始证据。目标 CPU ISA 后端、NPU 详细仿真、NoC/D2D/DRAM 联动、RTL 和综合库在本地工具、项目源码和归档文件名中未发现。目标 tiling、SRAM 搬移和网络反馈无既有实现证据。详见 [能力表](CAPABILITY_MATRIX.csv)。
- 三种 TD-MPC2 权重匹配已知 SHA-256。当前使用 Walker 的驱动与 checkpoint，历史 seed 106 有完整 500 步采集与配对 T0 摘要。旧 H100 时间戳、HBM 流量和资源先后关系留在源证据。
- Cosmos 两个核心模型快照链接存在且长度匹配历史 SHA-256 清单；当前只复查路径和长度。历史独立 NVIDIA 冒烟输出为 93 帧且 `cache_seen=false`，两条视频并未验证 WorldCache 复用。WorldCache 源码和 Cosmos 绑定仍需运行配对验证。
- WorldParticle 作者代码、fancy_fluid 权重、本地 NPZ 与历史原生 FlashAttention/邻域证据在工作区内。该负载本轮只审计资产。资料见 [历史证据表](EXISTING_EVIDENCE_INDEX.csv)。
