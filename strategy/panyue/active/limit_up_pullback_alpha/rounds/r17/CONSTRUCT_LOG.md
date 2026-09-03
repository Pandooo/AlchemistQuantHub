# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-25T00:00:06
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 27
- nav_end: 1.00651
- total_returns: 0.006510152149880044
- elapsed: 4.89s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 3134
- nav_end: 0.735458
- total_returns: -0.26454200559747154
- elapsed: 8.25s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 2288
- nav_end: 0.812689
- total_returns: -0.18731079192081912
- elapsed: 9.39s
- error: —
