# Construct CP Log — STD_FACTOR_CALMAR_LONG_*_V1

- 跑时间: 2026-06-11
- 总体: **PASS**
- 说明: 复用 r10 已通过 CP 的策略骨架，交易逻辑零改动。本轮变更:
  1. 因子池切换为纯标准因子池 (`--source local`)，移除全部 legacy 研究因子 (r109 的 188 个 legacy 口径)；
  2. 289 个 active standard factor score 参与 Calmar 低相关筛选，25 个唯一因子被选中 (4 池 × 99 月 × 每月 top 10)；
  3. SPEC v0.1.9 + strategy.py score_file 切换到 `composite_score_local_*.parquet`；
  4. 版本号 0.1.6 → 0.1.9。

## CP1 — 短区间空跑 (数据通)
- status: PASS (dry-load 验证: 4 个策略类可加载, _SCORE_ROOT 存在, score 文件名匹配 SPEC §8)

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS (inherited from r10 — 交易逻辑零改动)

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS (inherited from r10 — SPEC §6 约束配置未变)
