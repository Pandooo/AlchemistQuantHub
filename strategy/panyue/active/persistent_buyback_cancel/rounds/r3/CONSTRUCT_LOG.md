# Construct CP Log — PERSISTENT_BUYBACK_CANCEL_V1

- 跑时间: 2026-06-10T18:31:22
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 11
- trades: 0
- nav_end: 1.0
- total_returns: 0.0
- elapsed: 54.28s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1556
- trades: 467
- nav_end: 2.227335
- total_returns: 1.2273352564709628
- elapsed: 59.78s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1556
- trades: 471
- nav_end: 2.438061
- total_returns: 1.4380605727716809
- elapsed: 35.57s
- error: —
