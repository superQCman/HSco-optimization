# Concorde 小规模复现 · ROB 与重命名链路占用

按论文 §5.2.6，在原公开 CPI 数据的 104 个程序配置上采集新增占用标签，使用同一套解析特征、训练点和超参数训练两个预测输出。原作者的计时平台、训练数据和 Rename Queue 定义仍缺。 [论文 §5.2.6](https://arxiv.org/html/2503.23076v1#S5.SS2.SSS6) · [逐项复现总表](../../REPRODUCTION_STATUS.md)

## 实际完成

- 在公开 gem5 O3 上以只读探针读取每周期末状态，无完整重编或 CPU 源码改动。试点 4 组通过后完成其余 100 组。104 个 ROI 的有效配置、提交指令、周期和 120,302 项 system.* 统计与原仿真逐项一致。从工作区起点的下一周期采样到结束周期，共 7,007,044 个周期。 [原址与有效配置](../../configs/FROZEN_GRID.json) · [原始数据索引](../../derived/occupancy_reference.json) · [采样实现](../../tools/occupancy_probe.cc)
- ROB 每周期读取实际驻留的微操作数，按 ROB 容量归一化。重命名链路读取公开 gem5 Rename 至 IEW 的在途时间缓冲，占用用 renameWidth × renameToIEWDelay 个传输槽位归一化。原论文的私有 Rename Queue 未给出对应结构定义。对公开链路，在途槽位和与已重命名微操作数 × 延迟作守恒比较，窗边界残差最大为 6 项周期，符合容量边界。 [采样口径与预算](../../configs/BUDGET_LOCK.json) · [逐点标签](../../derived/occupancy_points.csv)
- 两个输出的训练都只读取原来的 56 个训练点，把修正过的 400 指令窗口特征原样使用。先封存 208 个预测，再用 44 个严格留出点计算误差。4 个归因配置另列。校验了 312 个原始文件的压缩和原始内容哈希，直方图支持复算。 [训练记录](../../runtime/outputs/fit_record.json) · [预测封存](../../derived/occupancy_prediction_seal.json)

| 公开 x86 指标 | 已见程序换硬件 24 点 MAPE | 未见程序 14 点 MAPE | 双留出 6 点 MAPE | 严格留出 44 点 MAPE | 严格留出平均绝对误差 |
| --- | ---: | ---: | ---: | ---: | ---: |
| ROB 占用 | 49.48% | 53.56% | 44.90% | 50.16% | 15.19 个百分点 |
| Rename 至 IEW 链路占用 | 32.46% | 96.70% | 97.08% | 61.71% | 24.51 个百分点 |

训练损失沿用 CPI 模型的相对误差，输出保留原 Softplus 形式。ROB 有 2 个严格留出点预测超过物理容量，本轮按原输出评分。作者报告 ROB 与 Rename Queue 的平均预测误差分别为 2.23% 和 2.50%。现有公开实验已经走通采样、特征复用、训练及独立评分，论文的精度指标和原 Rename Queue 数值仍未复现。 [统计原件](../../derived/occupancy_evaluation.json) · [论文结果](https://arxiv.org/html/2503.23076v1#S5.SS2.SSS6)

## 预算与复算

使用一个 CPU 串行执行 104 次已冻结的 gem5 O3 区域，试点 5.40 秒，其余 107.51 秒。两个离线拟合用时 14.50 秒。探针首次编译因库存 ROB 接口的非 const getter 停止，修正调用后一次通过。单个区域临时空间最多 323,584 字节。没有新采集应用轨迹、全量构建、下载、GPU、RTL 或综合，也无墙钟上限。 [预算实耗](../../derived/BUDGET_USED.json) · [实际命令](../../commands.log) · [原始日志](../../raw/P4/) · [首次编译原件](../../raw/P4/build_occupancy_sampler.log)

同版 Concorde 原样复跑需要可运行作者制品及获授权的标签。MIT 本次公开 ZIP 访问返回 429，成员尚不可查。公开结果可用于验证哪些输入机制已走通和哪些指标仍达不到论文，现阶段也保留 CPU DSE 的独立精度、排序、归因和总成本验收。 [作者公开入口核查](../../../20261128-wm-chiplet-p4-concorde-mit-deposit/derived/mit_deposit_inventory.json) · [阶段状态](phase_status.json)
