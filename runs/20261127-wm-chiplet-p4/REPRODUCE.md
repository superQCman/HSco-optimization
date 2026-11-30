# P4 证据复核

从工作区根目录复核冻结的输入、CPU 盲预测和阵列需求比较。

```sh
cd /path/to/HSco-optimization-2
sha256sum --quiet -c runs/20261127-wm-chiplet-p4/environment/budget_inputs.sha256 -c runs/20261127-wm-chiplet-p4/environment/parent_inputs.sha256
sha256sum --quiet -c runs/20261127-wm-chiplet-p4/calibration/CPU_FREEZE.sha256 -c runs/20261127-wm-chiplet-p4/calibration/NPU_FREEZE.sha256
python3 -B runs/20261127-wm-chiplet-p4/model/support_audit.py --check
```

实际测量命令是本轮 `model/run_reference.sh calibration`、`development` 与 `npu`，在固定本地镜像内单核离线运行。运行日志保留启动命令、CPU 亲和性、容器边界和计时结果。原始结果以独占新文件写入，要重新测量时需使用新运行目录和明确的后续预算。

[命令归档](commands.log) · [预算](configs/BUDGET_LOCK.json) · [预算实耗](derived/BUDGET_USED.json)
