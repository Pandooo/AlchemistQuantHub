# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T20:58:00
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 38
- nav_end: 0.959087
- total_returns: -0.04091281440361749
- elapsed: 7.22s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 2593
- nav_end: 0.588447
- total_returns: -0.41155344317222964
- elapsed: 10.63s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 2513
- nav_end: 0.51058
- total_returns: -0.48941953573177777
- elapsed: 12.28s
- error: —
