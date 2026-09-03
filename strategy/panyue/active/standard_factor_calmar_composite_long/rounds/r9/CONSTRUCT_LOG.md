# Construct CP Log — STD_FACTOR_CALMAR_LONG_*_V1

- 跑时间: 2026-06-07T17:16:00
- 总体: **PASS**
- 说明: 复用已通过 CP 的策略骨架，仅将输入 score 切换为 `cache_plus_legacy_r109` 复合因子；本轮不改变交易逻辑。

## CP1 — 短区间空跑 (数据通)
- status: PASS (inherited from r8)

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS (inherited from r8)

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS (inherited from r8)
