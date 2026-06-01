# cn_eq_stock_industry — 行业分类 matrix 衍生管线

## 概述

从已落地的 `.data/raw/gild/cn_eq_stock_industry/` 行业分类历史生成可直接消费的行业状态 matrix。

当前入口生成行业一级分类状态快照:

- 上游 raw: `classification.parquet` (旧申万 / 中信) + `change.parquet` (申万 2021 版)
- SW1 口径: PIT 拼接申万一级行业，`standard=41` 新版发布前沿用申万相关旧标准 9 / 24 / 38，发布后由 `change.parquet` 的 `standard=41` 接管
- ZX1 口径: 中信 `standard=37`
- 转换: 按 `infopubldate` 与 `canceldate` 还原每个事件日的完整 `symbol -> firstindustrycode` 状态快照
- 输出:
  - `.data/matrix/gild_cn_eq_stock_industry_sw1_firstindustrycode.parquet`
  - `.data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.parquet`

## 为什么需要本管线

旧 matrix 只是 `filter SW + pivot` 的稀疏事件行。每行只包含当天发生进入/变更事件的股票，缺失值无法区分“没有发生事件”和“明确退出/不属于”。因子后处理把它当成完整截面消费时，行业中性化覆盖会在部分事件日断点式下降。

本管线把 raw 中的区间语义还原为事件日完整状态快照:

1. 每条 raw 记录形成 `[infopubldate, canceldate)` 有效区间。
2. 事件日取所有 active 区间。
3. 同一股票多条 active 记录时，取 `infopubldate` 最新的一条；同日起点再按口径优先级打破平局。SW1 中 `standard=41` 优先级最高，因此新版发布后会覆盖仍 active 的旧申万口径。
4. 没有 active 行业记录的股票在该事件日为 `NaN`，该 NaN 是显式状态，不应被消费端无条件 ffill 覆盖。

## 使用

```bash
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_industry/build_industry_matrix.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_industry/build_industry_matrix.py --scheme all
```

## 已知限制

- `sw1` matrix 是拼接产物，不再代表单一申万版本；需要纯旧版或纯 2021 版时应另建独立 matrix。
- 本管线保留既有 `zx1` matrix 的中信 standard=37 口径。
- `canceldate` 按区间右开处理，即记录在 `canceldate` 当日不再有效；如果同日有新记录，则新记录生效。
