# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T21:05:10
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 59
- nav_end: 0.914726
- total_returns: -0.08527350171697134
- elapsed: 7.42s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 7187
- nav_end: 0.354514
- total_returns: -0.6454860363683015
- elapsed: 14.55s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 800
- nav_end: 1.082301
- total_returns: 0.08230126401497095
- elapsed: 11.57s
- error: —
