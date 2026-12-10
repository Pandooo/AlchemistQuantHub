# Construct CP Log — PERSISTENT_BUYBACK_CANCEL_V1

- 跑时间: 2026-06-10T16:46:43
- 总体: **PASS**

## CP1 — 短区间空跑 (数据通)
- status: PASS
- portfolio_rows: 11
- trades: 0
- nav_end: 1.0
- total_returns: 0.0
- elapsed: 32.99s
- error: —

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS
- portfolio_rows: 1556
- trades: 467
- nav_end: 2.227335
- total_returns: 1.2273352564709628
- elapsed: 42.25s
- error: —

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS
- portfolio_rows: 1556
- trades: 470
- nav_end: 2.068536
- total_returns: 1.0685357827705437
- elapsed: 24.79s
- error: —
