# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T22:34:33
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 51
- nav_end: 0.96021
- total_returns: -0.039790232481390464
- elapsed: 5.72s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 3413
- nav_end: 0.868351
- total_returns: -0.1316487577807337
- elapsed: 9.32s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 1422
- nav_end: 1.142457
- total_returns: 0.14245666205305674
- elapsed: 9.69s
- error: —
