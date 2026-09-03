# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T18:54:53
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 11
- trades: 21
- nav_end: 0.956598
- total_returns: -0.043401834427315045
- elapsed: 4.86s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 21
- nav_end: 1.147821
- total_returns: 0.14782118345598572
- elapsed: 8.29s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 21
- nav_end: 0.919932
- total_returns: -0.08006768233522188
- elapsed: 9.39s
- error: —
