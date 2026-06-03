# cn_eq_stock_valuation_1d — 估值 matrix 衍生管线

## 概述

从 `.data/raw/gild/cn_eq_stock_valuation_1d/` 每日估值 raw 构建 A 股市值类 matrix。

当前入口生成:

- `.data/matrix/gild_cn_eq_stock_valuation_1d_totalmv.parquet`
- `.data/matrix/gild_cn_eq_stock_valuation_1d_negotiablemv.parquet`

## 使用

```bash
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_valuation_1d/build_valuation_matrix.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_valuation_1d/build_valuation_matrix.py
```

## 已知限制

- 聚源原始单位为元；消费端如和万元口径字段混用需要显式换算。
- 2027 分区为供应商未来占位，构建时默认排除。
