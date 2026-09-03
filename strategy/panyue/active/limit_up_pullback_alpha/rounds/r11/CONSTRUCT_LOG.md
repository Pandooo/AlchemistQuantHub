# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T21:00:41
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 59
- nav_end: 0.914726
- total_returns: -0.08527350171697134
- elapsed: 8.08s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 3883
- nav_end: 0.436776
- total_returns: -0.5632236312467491
- elapsed: 11.36s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 1474
- nav_end: 1.119206
- total_returns: 0.11920589106546653
- elapsed: 11.81s
- error: —
