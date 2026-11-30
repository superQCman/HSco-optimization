# 复现本轮证据

工作目录为 `/path/to/HSco-optimization-2`。机制单测可直接复跑，归档中的事件流也可以单独复核。实际执行的命令及输出索引见 [commands.log](commands.log)。

```sh
cd /path/to/HSco-optimization-2
timeout 30s python3 -B runs/20261127-wm-chiplet-p3-replay/model_snapshot/test_mechanisms.py
prlimit --as=3221225472 -- timeout 200s python3 -B runs/20261127-wm-chiplet-p3-replay/model_snapshot/verify_events.py
```

原始复核命令使用 `--output runs/20261127-wm-chiplet-p3-replay/derived/PAIR_COMPARISON.json` 保存结果。省略该参数只校验证据。

重新评价可复制 [A 请求](configs/request_A.json) 和 [B 请求](configs/request_B.json)，将副本的 `output` 指向新的空目录，再传给同目录的 `evaluate.py`。该入口在发出物理事件前核对有效配置哈希与该轨迹的配对证据。GPU 真轨迹及其原始数值检查位于 `raw/P2/td_capture/`，一次完整采集需要本地镜像、权重和 H100。计算条件和上限见 [冻结预算](configs/BUDGET_LOCK.json)。
