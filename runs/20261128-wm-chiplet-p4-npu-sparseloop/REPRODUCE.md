# 复核论文复现、局部 RTL 与 A/B 回放

先查 [执行命令](commands.log)、[本轮配置和预算](configs/PAPER_BUDGET_LOCK.json) 和 [阶段报告](phases/P4/PHASE_REPORT.md)。命令记录包含 CWD 和顶层 argv。每个 Timeloop 和 RTL 子进程的原始 argv 也保存在对应的 case 目录或 launch JSON。旧 P3 运行及其数据只读。

## 已存证据的复核

在本轮运行目录执行下列脚本。校验源文件指纹、成功用例数、实际轨迹身份、预测和观测的顺序、留出误差、两档回放及 PDF 页数。

~~~bash
/usr/bin/python3 -B tools/verify_round.py
~~~

报告的数据来自 [论文逐点结果](derived/PAPER_RESULTS.csv)、[本地时序逐点表](derived/RTL_SERVICE_ERRORS.csv) 和 [排序复算](derived/AB_RERANK.json)。二进制、RTL 组件、作者配置与证据的指纹可查 [本地 RTL 后端](sources/BACKENDS.json)、[论文用例清单](configs/PAPER_CASES.json)、[局部 RTL 用例](configs/RTL_TRIALS.json) 和 [A/B 冻结](configs/REPLAY_BUDGET_LOCK.json)。

## 另开目录复跑

按已有来源和配置在新的运行目录冻结预算。作者 Fig.1 使用已核对版本的原版 mapper。Fig.12、表 7、Fig.13 和 Fig.15 使用作者制品的固定映射。真实掩码使用官方原始模型及路径重定位，可用 SCons 官方优化构建复跑。900／600 MHz 来自 P3 配置中的假设，以 RTL 的沿计数作原始单位。

真实尾块使用 H100 本地离线镜像重取，开始前核对可用 GPU。一次只跑锁定的 Walker 第 0 步。四份 FP32 数组及其衍生总线字只进入已声明的临时目录。图表和结果保留指纹与差异摘要。A/B 回放按封存指纹复用原功能证据，选择方案仍采用 P3 给定的 D2D、DRAM 和 CPU 参数。 [临时数据边界](configs/FRAGMENT_BUDGET_LOCK.json)

