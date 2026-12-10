# Construct CP Log — TPM_300_TPWT

- 跑时间: 2026-07-07T14:40:37
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 11
- trades: 0
- nav_end: 1.0
- total_returns: 0.0
- elapsed: 1.05s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1560
- trades: 3497
- nav_end: 5.585183
- total_returns: 4.58518305960584
- elapsed: 4.04s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1560
- trades: 3497
- nav_end: 5.585183
- total_returns: 4.58518305960584
- elapsed: 3.93s
- error: —
