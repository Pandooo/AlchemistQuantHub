# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-25T09:34:13
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 21
- nav_end: 1.004994
- total_returns: 0.00499430149836555
- elapsed: 6.36s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 1907
- nav_end: 0.433058
- total_returns: -0.5669416285250424
- elapsed: 9.06s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 1613
- nav_end: 0.301694
- total_returns: -0.6983058349557123
- elapsed: 10.48s
- error: —
