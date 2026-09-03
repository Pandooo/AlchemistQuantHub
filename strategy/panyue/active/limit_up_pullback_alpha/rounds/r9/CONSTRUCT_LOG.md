# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T20:54:39
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 59
- nav_end: 0.914726
- total_returns: -0.08527350171697134
- elapsed: 6.93s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 3883
- nav_end: 0.436776
- total_returns: -0.5632236312467491
- elapsed: 11.60s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 3079
- nav_end: 0.280691
- total_returns: -0.7193094721613444
- elapsed: 12.85s
- error: —
