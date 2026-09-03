# Construct CP Log — FMT_H3_N3_IC_NV_W6_C6_FW_V2

- 跑时间: 2026-06-12T20:09:52
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 10
- trades: 67
- nav_end: 0.959074
- total_returns: -0.04092566916291285
- elapsed: 3.63s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 2778
- trades: 36574
- nav_end: 0.480848
- total_returns: -0.5191521086080222
- elapsed: 13.75s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 2778
- trades: 36841
- nav_end: 0.774989
- total_returns: -0.22501065384606467
- elapsed: 610.11s
- error: —
