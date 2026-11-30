# 依赖缺口

| 项目 | 影响 | 证据 |
|---|---|---|
| 工作区 Git 元数据缺失 | 无法保存真实 commit 或 dirty patch，适用的源码与权重使用内容哈希 | raw/P0/git_baseline.log |
| 目标 CPU、NPU、NoC、D2D、DRAM 的现成可执行后端缺失 | P3 采用显式假设的地址无关事件模型。精度与时钟参数需要独立标定 | raw/P0/backend_inventory.log |
| RTL、综合库、SRAM 宏、PHY、面积与功耗边界缺失 | 物理实现与 PPA 可行性未知 | raw/P0/target_archive_scope.log |
| Cosmos＋WorldCache 尚无配对复用采集 | 保留独立前端阻塞，已有 Cosmos 视频只能支持基线 | raw/P0/adapter_source_details.log |
| WorldParticle 当前没有目标回放 | 保留原始源码、数据、权重和既有档案，未在本轮发起运行 | raw/P0/cross_model_asset_checks.log |
