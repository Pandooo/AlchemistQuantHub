# Construct CP Log — FACTOR_DOMAIN_MONITOR_V1

- 跑时间: 2026-08-24T15:25:33
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 11
- trades: 60
- nav_end: 0.986153
- total_returns: -0.013846955974719521
- elapsed: 38.12s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1568
- trades: 9886
- nav_end: 0.622046
- total_returns: -0.37795422277999546
- elapsed: 41.68s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1568
- trades: 10087
- nav_end: 0.781352
- total_returns: -0.21864757136195856
- elapsed: 171.16s
- error: —
