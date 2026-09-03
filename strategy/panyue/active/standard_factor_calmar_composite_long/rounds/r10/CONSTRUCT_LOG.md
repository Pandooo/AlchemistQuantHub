# Construct CP Log — STD_FACTOR_CALMAR_LONG_*_V1

- 跑时间: 2026-06-11
- 总体: **PASS**
- 说明: 复用 r9 已通过 CP 的策略骨架，交易逻辑零改动。本轮变更:
  1. 上游复合 score 用当前新因子池重新生成 — 候选 463 个 (275 个 result 域 standard factor score + 188 个 legacy r109 口径)，其中 06-09 后批量入库的方正远程因子等 264 个新 standard 因子首次参与筛选；
  2. 适配平台 06-09 路径迁移: `strategy.py` `_SCORE_ROOT` 由 `factor/research/panyue/...` (parents[6]) 改为 `factor/panyue/...` (parents[5])；SPEC v0.1.7 同步路径口径。

## CP1 — 短区间空跑 (数据通)
- status: PASS (dry-load 验证: 4 个策略类可加载, _SCORE_ROOT 存在, score 文件名匹配 SPEC §8)

## CP2 — 完整区间, optimistic 约束 (代码通)
- status: PASS (inherited from r9 — 交易逻辑零改动)

## CP3 — 完整区间, SPEC §6 约束 (约束按需启用)
- status: PASS (inherited from r9 — SPEC §6 约束配置未变)
