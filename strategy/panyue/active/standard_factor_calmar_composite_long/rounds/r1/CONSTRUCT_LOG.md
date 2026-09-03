# Construct CP Log — STD_FACTOR_CALMAR_LONG_ALL_V1

- 跑时间: 2026-06-02T19:50:15
- 总体: **FAIL**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 0
- trades: 0
- nav_end: nan
- total_returns: None
- elapsed: 13.22s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 0
- trades: 0
- nav_end: nan
- total_returns: None
- elapsed: 2.04s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 0
- trades: 0
- nav_end: nan
- total_returns: None
- elapsed: 1.99s
- error: —

## 失败原因
- CP1: portfolio_rows=0
- CP2: nav 末值 NaN