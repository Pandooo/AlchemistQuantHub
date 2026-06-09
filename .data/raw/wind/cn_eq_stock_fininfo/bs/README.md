---
matrix_schema:
  ann_date_col: ann_dt
  biz_date_col: report_period
  symbol_col: wind_code
  form: OTV
  field_roles:
    ann_date: ann_dt
    biz_date: report_period
    symbol: wind_code
---

# BS — 资产负债表 (Balance Sheet)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]

来源表: `AShareBalanceSheet`

时点余额类科目，反映报告期末资产/负债/权益状况。BS 仅产出 MRQ 和 MRQ_YOY。

## 可用口径

| 口径 | 类型 | 说明 |
|------|------|------|
| MRQ | 原始 | 原始报表值。IS/CF 为年初至今累计（flow_ytd）或半年度（flow_semi），BS 为时点余额。 |
| MRQ_YOY | 衍生 | MRQ 口径同比增长率。`(MRQ_curr_year - MRQ_prev_year) / |MRQ_prev_year|`。 |


> **前视偏差警告 (Look-Ahead Bias)**
>
> `ann_dt` / `actual_ann_dt` 字段标识公告日期。
> **构建因子/信号时必须按 `ann_dt <= signal_date` 过滤**，
> 否则会使用到当时尚未披露的数据，引入前视偏差。

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/wind/cn_eq_stock_fininfo/bs/Q/2024.parquet')
signal_date = '20240630'
df_at_D = df[df['ann_dt'] <= signal_date]
```

详细字段列表见各口径子目录的 README。
