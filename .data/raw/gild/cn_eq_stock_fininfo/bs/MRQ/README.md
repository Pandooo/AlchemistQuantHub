---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  state_semantics: pit_financial_statement_raw
  missing_semantics: preserve_source_nan_no_fill
  vendor_computed: false
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# BS/MRQ — 原始报表值

## 数据来源

聚源 JYDB `LC_BalanceSheetAll` + `LC_STIBBalanceSheet` (科创板)，
由 `data_pipeline/sources/gild/` 半自动搬运管线导入。
用途: A 股资产负债表 MRQ 原始时点余额, PIT 多版本保留, 策略/因子回测的权威源之一。

## 计算公式

原始报表数据，不做任何衍生计算。

- IS/CF: 年初至今累计值 (flow_ytd) + 半年度值 (flow_semi) + 时点余额 (balance/balance_semi)
- BS: 时点余额（全字段）

## 包含字段



BS MRQ 包含资产负债表全量字段（约 233 列），为原始报表数据。
字段定义详见 `skills/gild/references/tables_stock.md`。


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
df = pd.read_parquet('.cache/gild/cn_eq_stock_fininfo/bs/MRQ/2024.parquet')
df_at_D = (
    df[df['infopubldate'] <= D]
    .sort_values('infopubldate')
    .drop_duplicates(subset=['secucode', 'enddate'], keep='last')
)
```

## 存储

路径: `.cache/gild/cn_eq_stock_fininfo/bs/MRQ/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
