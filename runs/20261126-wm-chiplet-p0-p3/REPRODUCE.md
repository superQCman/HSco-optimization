# 复现与证据路径

工作目录是 `/path/to/HSco-optimization-2`。下列只读命令在本轮执行过，可重跑定向机制单测。

```sh
cd /path/to/HSco-optimization-2
timeout 30s python3 -B runs/20261126-wm-chiplet-p0-p3/model_snapshot/test_mechanisms.py
```

`runs/20261126-wm-chiplet-p0-p3/model_snapshot/verify_events.py` 重新读取两份已归档的 gzip JSONL，逐项核对数据版本、块覆盖、资源槽、流量、整数时基与最终动作完成。实际执行时加了 `--output runs/20261126-wm-chiplet-p0-p3/derived/PAIR_COMPARISON.json`。再次核对时省略 `--output` 即可保留原有证据。

本轮两条评价命令如下。冻结请求里的输出目录已占用。复算事件时，在新请求里只换 `output` 路径。输入轨迹、硬件、软件和保真度保持归档配置。

```sh
prlimit --as=3221225472 -- timeout 120s python3 -B runs/20261126-wm-chiplet-p0-p3/model_snapshot/evaluate.py runs/20261126-wm-chiplet-p0-p3/configs/request_A.json
prlimit --as=3221225472 -- timeout 120s python3 -B runs/20261126-wm-chiplet-p0-p3/model_snapshot/evaluate.py runs/20261126-wm-chiplet-p0-p3/configs/request_B.json
```

采集及数值对照重跑需要本工作区的固定源码、权重与已有 Docker 镜像，以及一次新的预算锁定。在当前 run 中，GPU 入口已经执行完 P0 1 个 90 秒上限容器、P2 1 个 150 秒上限容器和 P3 1 个 150 秒上限容器。命令原始参数、返回码、标准输出与宿主资源记录对应 [commands.log](commands.log) 和 [cost_ledger.csv](cost_ledger.csv)。无 Git 工作树时，以 [TD 源码及权重哈希](environment/td_source.sha256) 追踪原始输入。
