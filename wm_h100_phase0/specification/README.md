# WM H100 Phase 0 v1 | Codex 任务包

解压后，将 `START_CODEX.txt` 全文交给 H100 平台 Codex，并让其读取整个目录。`TASK.md` 为主执行规范，`QUALIFICATION_PROTOCOL.md` 是统一门槛及测量方法，`IR_CONTRACT.md` 规定逻辑和物理 trace 分离，`gate_template.json` 用于复制为每个 benchmark 的实际验收记录，`SOURCES.md` 为公开来源与版本核对入口。

本包仅提供实验计划、数据契约及验收模板；尚未部署模型、访问 H100 或测得新结果。正式 DSE 必须由目标架构可信 evaluator 支持；H100 proxy 筛查不替代正式 G4。
