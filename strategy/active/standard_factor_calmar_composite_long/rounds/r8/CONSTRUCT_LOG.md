# Construct CP Log — STD_FACTOR_CALMAR_LONG_ALL_V1

- 跑时间: 2026-06-02T21:04:41
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 100
- nav_end: 0.955164
- total_returns: -0.044836290982449234
- elapsed: 16.81s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 2015
- trades: 17627
- nav_end: 1.806986
- total_returns: 0.8069861747572138
- elapsed: 23.44s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 2015
- trades: 17551
- nav_end: 1.683867
- total_returns: 0.6838668946366471
- elapsed: 25.59s
- error: —
