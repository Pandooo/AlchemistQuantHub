# Construct CP Log — PERSISTENT_BUYBACK_CANCEL_V1

- 跑时间: 2026-06-10T16:09:17
- 总体: **FAIL**

## CP1 — 短区间空跑 (数据通)
- status: FAIL
- portfolio_rows: 0
- trades: 0
- nav_end: nan
- total_returns: None
- elapsed: 49.82s
- error: ValueError: Length mismatch: Expected axis has 3 elements, new values have 4 elements

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: FAIL
- portfolio_rows: 0
- trades: 0
- nav_end: nan
- total_returns: None
- elapsed: 59.74s
- error: ValueError: Length mismatch: Expected axis has 3 elements, new values have 4 elements

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: FAIL
- portfolio_rows: 0
- trades: 0
- nav_end: nan
- total_returns: None
- elapsed: 63.22s
- error: ValueError: Length mismatch: Expected axis has 3 elements, new values have 4 elements

## 失败原因
- CP1: ValueError: Length mismatch: Expected axis has 3 elements, new values have 4 elements
- CP2: ValueError: Length mismatch: Expected axis has 3 elements, new values have 4 elements
- CP3: ValueError: Length mismatch: Expected axis has 3 elements, new values have 4 elements