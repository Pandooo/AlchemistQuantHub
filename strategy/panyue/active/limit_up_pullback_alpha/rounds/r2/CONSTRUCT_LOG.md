# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T19:00:58
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 11
- trades: 73
- nav_end: 0.979045
- total_returns: -0.020955424062488515
- elapsed: 4.62s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 910
- nav_end: 0.946682
- total_returns: -0.053317501911310794
- elapsed: 7.14s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 755
- nav_end: 0.882973
- total_returns: -0.11702714792638214
- elapsed: 8.15s
- error: —
