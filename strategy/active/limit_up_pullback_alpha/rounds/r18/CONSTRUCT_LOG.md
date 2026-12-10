# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-25T00:17:57
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 24
- nav_end: 1.022269
- total_returns: 0.022268778069388873
- elapsed: 4.89s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 2901
- nav_end: 2.154467
- total_returns: 1.1544668641072726
- elapsed: 8.02s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 1159
- nav_end: 1.59593
- total_returns: 0.5959300312230962
- elapsed: 8.43s
- error: —
