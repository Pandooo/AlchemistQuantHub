# Construct CP Log — AI_FACTOR_DOMAIN_MONITOR_V1

- 跑时间: 2026-08-17T10:02:11
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 12
- trades: 177
- nav_end: 1.012232
- total_returns: 0.012231583991479722
- elapsed: 59.19s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1561
- trades: 28642
- nav_end: 1.314775
- total_returns: 0.31477525043093313
- elapsed: 76.37s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1561
- trades: 28477
- nav_end: 1.228011
- total_returns: 0.22801121196953011
- elapsed: 296.02s
- error: —
