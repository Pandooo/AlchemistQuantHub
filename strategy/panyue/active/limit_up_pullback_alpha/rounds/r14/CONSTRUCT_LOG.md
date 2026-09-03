# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T22:40:43
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 51
- nav_end: 0.96021
- total_returns: -0.039790232481390464
- elapsed: 5.59s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 3405
- nav_end: 0.852916
- total_returns: -0.1470842489408848
- elapsed: 9.36s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 3626
- nav_end: 0.429716
- total_returns: -0.5702843805767579
- elapsed: 11.44s
- error: —
