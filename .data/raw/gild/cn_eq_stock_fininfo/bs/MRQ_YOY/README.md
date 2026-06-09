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

# BS/MRQ_YOY — MRQ 口径同比增长率

## 数据来源

基于 `.cache/gild/cn_eq_stock_fininfo/bs/MRQ/` 衍生 (上游来源: 聚源 JYDB `LC_BalanceSheetAll` + `LC_STIBBalanceSheet` 科创板)，
由 `data_pipeline/sources/gild/cn_eq_stock_fininfo_x/` 衍生管道按 MRQ 同比公式计算。
用途: 资产负债表单季同比增速因子, 观察资本结构/规模 YoY 变化。

## 计算公式

```
MRQ_YOY = (MRQ[enddate,Y] - MRQ[enddate,Y-1]) / |MRQ[enddate,Y-1]|
```

- 分母取绝对值
- 分母为零时输出 NaN

## 包含字段



BS MRQ_YOY 包含资产负债表的所有数值字段（约 220 列）。
字段列表请参考 MRQ 口径。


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
df = pd.read_parquet('.cache/gild/cn_eq_stock_fininfo/bs/MRQ_YOY/2024.parquet')
df_at_D = (
    df[df['infopubldate'] <= D]
    .sort_values('infopubldate')
    .drop_duplicates(subset=['secucode', 'enddate'], keep='last')
)
```

## 存储

路径: `.cache/gild/cn_eq_stock_fininfo/bs/MRQ_YOY/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
