# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T20:41:55
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 33
- nav_end: 0.937043
- total_returns: -0.06295659481906268
- elapsed: 7.02s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 2082
- nav_end: 0.242224
- total_returns: -0.7577755169853106
- elapsed: 9.67s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 644
- nav_end: 0.592293
- total_returns: -0.4077072980832499
- elapsed: 10.44s
- error: —
