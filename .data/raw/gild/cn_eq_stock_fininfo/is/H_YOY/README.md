---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  state_semantics: platform_financial_derived_pit
  missing_semantics: preserve_source_nan_no_fill
  vendor_computed: false
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
  raw_derivation: platform_derived_from_gild_mrq_financial_statement
---

# IS/H_YOY — H 口径同比增长率

## 计算公式

```
H_YOY = (H[enddate,Y] - H[enddate,Y-1]) / |H[enddate,Y-1]|
```

- 分母取绝对值
- 分母为零时输出 NaN
- 仅含 06-30 和 12-31 报告期

## 包含字段

共 4 列

#### flow_semi (4 列)

| 字段名 | 说明 |
|--------|------|
| `salesrevenue` | 销售商品收入 (旧准则补充) |
| `otheroperatingincome` | 其他经营收入 (旧准则补充) |
| `salescost` | 销售商品成本 (旧准则补充) |
| `otheroperationalcost` | 其他经营成本 (旧准则补充) |


## 主键

`(secucode, enddate, infopubldate)`

> **前视偏差警告 (Look-Ahead Bias)**
>
> 本数据集**未去重**，保留了所有历史公告版本（正式报告 + 修正公告 + 预报/草案）。
> 每条记录的 `infopubldate` 表示该版本信息的**实际可用时点**。
>
> **构建因子/信号时必须按 `infopubldate <= signal_date` 过滤**，
> 否则会使用到当时尚未披露的修正值，引入前视偏差。

## PIT 使用规范

```python
import pandas as pd

# 获取 signal_date D 时可用的最新数据
df = pd.read_parquet('.cache/gild/cn_eq_stock_fininfo/is/H_YOY/2024.parquet')
df_at_D = (
    df[df['infopubldate'] <= D]
    .sort_values('infopubldate')
    .drop_duplicates(subset=['secucode', 'enddate'], keep='last')
)
```

## 存储

路径: `.cache/gild/cn_eq_stock_fininfo/is/H_YOY/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
