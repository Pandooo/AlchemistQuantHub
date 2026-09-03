# Construct CP Log — STD_FACTOR_CALMAR_LONG_ALL_V1

- 跑时间: 2026-06-02T20:00:36
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 339
- nav_end: 0.919173
- total_returns: -0.08082701869123177
- elapsed: 16.75s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 2015
- trades: 68437
- nav_end: 1.743275
- total_returns: 0.7432745556409455
- elapsed: 67.24s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 2015
- trades: 68387
- nav_end: 1.626336
- total_returns: 0.6263358926695541
- elapsed: 70.06s
- error: —
