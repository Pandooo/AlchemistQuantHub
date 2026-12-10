# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T20:06:12
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 79
- nav_end: 0.937462
- total_returns: -0.06253798926936394
- elapsed: 7.28s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 9922
- nav_end: 0.390468
- total_returns: -0.6095317595383358
- elapsed: 14.84s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 7073
- nav_end: 0.449909
- total_returns: -0.5500905240426894
- elapsed: 16.57s
- error: —
