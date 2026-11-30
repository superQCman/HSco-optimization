# HSco-optimization

这是动态 World Model 芯粒设计空间探索项目的**重启前轻量快照**（2026-11-30）。它保留交接、方法、项目代码和关键数值证据，不是原工作树的完整镜像。

## 接续入口

**先读：[项目接续指南（最终目标、已验证结果、瓶颈和下一步）](PROJECT_CONTINUATION_CN.md)。**

- [交接记录](HANDOFF.md) · [当前状态](WM_CHIPLET_DSE_STATUS_CN.md) · [总体计划](WM_CHIPLET_DSE_PLAN_CN.md)
- [P4 CPU 验收标准](P4_CPU_WALKER_ACCEPTANCE_CN.md) · [Walker 119 最新报告](runs/20261129-walker-cpu-window-parity/REPORT_CN.md) · [准入状态](runs/20261129-walker-cpu-window-parity/GATE_STATUS.json)
- [Walker 151 暂停时的归档](runs/20261129-wm-chiplet-cpu-fusion-row-state/closeout/PHASE_REPORT.md) · [已核对点](runs/20261129-wm-chiplet-cpu-fusion-row-state/closeout/POINTS.csv) · [配对排序](runs/20261129-wm-chiplet-cpu-fusion-row-state/closeout/PAIRS.csv)

Walker 119 的采样及同分 `topk` 已通过独立算子验证，第二步仍因相近候选的分数次序翻转而未通过闭环动作验收。完整窗口精度与同质量 10× 尚未测定。Walker 151 已核对的部分结果保留，原挂起进程已不在进程表，不能用本仓库恢复进程。

## 快照内容和限制

保留项目主文档、核心 Python/C/C++/RTL 和复现脚本、重点实验的文本配置、报告及统计。未纳入模型权重、数据集和原始大文件、第三方源码整包、二进制、容器/依赖环境、构建缓存、机器环境文件和凭据。旧报告部分链接需在原工作树中查看；部分脚本需补齐原始资产，并按新机器调整路径、检查挂载及预算后再运行。历史冻结记录中的哈希描述原始实验；快照中的部分本地路径已替换。

验证本快照选定文件的校验和：`sha256sum -c SNAPSHOT_HASHES.sha256`。
