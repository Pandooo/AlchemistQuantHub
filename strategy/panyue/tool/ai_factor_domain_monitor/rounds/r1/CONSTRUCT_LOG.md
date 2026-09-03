# Construct CP Log — AI_FACTOR_DOMAIN_MONITOR_V1

- 跑时间: 2026-08-16T17:15:49
- 总体: **FAIL — CP3 性能门控未通过，且原脚本误判空结果为 PASS**
- 区间审计: 本轮脚本未识别带 Markdown 格式的 SPEC 起止时间，实际误跑 `2020-01-01～2024-12-31`；该格式已修正，CP2 结果只作诊断，不作为正式完整区间 PASS。

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 11
- trades: 164
- nav_end: 1.010107
- total_returns: 0.010106735530042377
- elapsed: 46.19s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 21006
- nav_end: 1.229327
- total_returns: 0.22932690856726778
- elapsed: 51.79s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: FAIL
- portfolio_rows: 0
- trades: 0
- nav_end: nan
- total_returns: None
- elapsed: 5635.00s
- error: `MatrixDataSource.is_suspended()` 在每笔订单校验时重复读取 parquet schema；运行 5635 秒后人工中止。中断被 rqalpha 转为空结果，原 checkpoint evaluator 未检查 CP3 portfolio/nav/trades，因而产生假 PASS。

## 失败原因与下一步门控

- CP3 `portfolio_rows=0`、`nav_end=NaN`，不满足有效回测结果，禁止视为 construct 完成。
- 采样栈定位到 `quant_core/data/rqalpha_bridge/data_source.py:is_suspended` → `MatrixAdapter.get_matrix` → `store.index_nlevels/read_schema` 的逐订单重复 IO。
- 该修复属于 beta `quant_core.strategy/rqalpha_bridge` 性能改动，按项目规则必须先取得用户确认，再走 `auto-quant-core:improve → align → archive`。
- 未经修复不得启动 155-cell bulk 回测；禁止通过缩区间、降频或关闭 suspension 约束取得表面 PASS。
