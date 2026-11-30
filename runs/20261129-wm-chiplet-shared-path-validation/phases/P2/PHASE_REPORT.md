# P2 · Walker 种子 119 的独立真实窗口

固定原 checkpoint、AdaReP 阈值、FP32 和 A／B 共同算术模板，在一张 H100 上按事先封存的种子采集 32 步。A 无采集、A 有采集、B 无采集三次复放的动作、观测、分支、游标和回报逐位一致。日志重算 46,565 次 ATen 调用的签名。两档各有 4,264 个 GEMM 正确性比较，通过原容差。 [输入封存](../../configs/NEW_WINDOW_INPUT_SEAL.json) · [功能资格](../../raw/P2/walker_119/qualification.json) · [逐候选功能证据](../../raw/P2/walker_119/equivalence.json)

观测到 1 步初始规划、21 步偏差重规划、3 步计划耗尽重规划和 7 步自然复用。完整 500 步质量指标在本窗口之外。逻辑 IR 取自真实工作、依赖和数据版本。源端 H100 时间只用于采集成本。 [IR 与封存](../../derived/NEW_WALKER_IR_SEAL.json) · [轨迹审计](../../workloads/tdmpc2_adarep/trace_audit.json) · [原始 GPU 日志](../../raw/P2/gpu_new_walker.log)
