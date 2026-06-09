# cn_eq_stock_consensus_by_year

## 概述

本目录从已落地的 `.data/raw/gogoal/consensus/` 年度分区派生 GoGoal 个股一致预期 by-year 矩阵。管线只做 raw-state 转 matrix，不直连 GoGoal Oracle，不新增 raw 拉取逻辑。

## 输入

- raw 目录: `.data/raw/gogoal/consensus/`
- raw 前置文档: `.data/raw/gogoal/consensus/README.md`
- 关键列: `stock_code`, `con_date`, `con_year`

## 输出

- matrix 命名: `gogoal_cn_eq_stock_consensus_by_year_<field>`
- form: `OTV`
- index: `MultiIndex(ann_date=con_date, biz_date=con_year-12-31)`
- columns: 个股代码，经 `raw_to_matrix` 标准化为 Wind 风格

## 运行

```bash
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_consensus_by_year/build_consensus_by_year_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_consensus_by_year/build_consensus_by_year_matrices.py
```

默认只构建当前缺失字段；已存在 matrix 会跳过，除非显式传入 `--force`。

## 约束

- 不在本目录新增 raw 拉取逻辑。
- 不直接写 `.data/matrix/*.parquet`；所有写入必须走 `MatrixBuilder.build_from_raw`。
- 旧有 `con_np_type`, `con_np_yoy`, `con_or_yoy` 矩阵默认不覆盖，避免影响已完成的 F2 smoke 对齐基准。
