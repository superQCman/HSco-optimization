# 首次进入模型评测的两个实际程序

从本地 Embench 固定归档提取 CRC32 和 EDN FIR 原始内核。两份二进制分别通过独立校验，再由 QEMU 与 LLVM 提取功能轨迹。预测先封存，再运行两个程序各四个 O3 参考，逐条比对提交。事先指定的混合标定修正版平均误差为 **83.20%**。三项修正的可达下界为 **40.04%**。顺序解码取得的已提交微操作数和种类在全部八点与 O3 一致，下一步用这些输入检验宽度与 ROB 的宏指令近似。首次逐窗诊断缺少辅助模块的搜索路径，修正后重读同一批探针，全部仿真与预测均沿用原件。 [逐点评分](../../derived/point_errors.csv) · [公式下界](../../derived/structural_limit.json) · [微操作检验](../../derived/functional_microop_verification.json) · [完整对照及论文差异](../../../20261128-wm-chiplet-p4-concorde-hpcg-independent-grid/phases/P4/PHASE_REPORT.md)
