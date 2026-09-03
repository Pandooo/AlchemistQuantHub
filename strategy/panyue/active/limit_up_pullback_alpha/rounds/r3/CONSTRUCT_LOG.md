# Construct CP Log — LIMIT_UP_PULLBACK_ALPHA_V1

- 跑时间: 2026-05-24T19:03:09
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 70
- nav_end: 0.950962
- total_returns: -0.04903838411820505
- elapsed: 4.55s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1212
- trades: 920
- nav_end: 0.839479
- total_returns: -0.16052114332668654
- elapsed: 6.67s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1212
- trades: 918
- nav_end: 0.835086
- total_returns: -0.16491383094746082
- elapsed: 7.99s
- error: —
