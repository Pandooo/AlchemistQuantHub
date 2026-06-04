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

# IS/H — 半年度值

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/wind/cn_eq_stock_fininfo/is/README|↑ is]]

## 计算公式

```
H1 (report_period.month=6):   直接取 MRQ[0630]
Annual (report_period.month=12):
  flow_semi:    Annual = MRQ[1231] - MRQ[0630]  (差分)
  balance_semi: 直接取 MRQ[1231]  (透传)
```

- 仅输出 06-30 和 12-31 两个报告期
- 仅含 `flow_semi` 和 `balance_semi` 类字段

## 包含字段

共 39 列（含元数据），36 个年份文件

#### flow_semi (1 列)

| 字段名 | 说明 |
|--------|------|
| `ebitda` | 息税折旧摊销前利润 |

#### other (1 列)

| 字段名 | 说明 |
|--------|------|
| `unconfirmed_invest_loss` | 未确认投资损失 |

## 主键

`(wind_code, report_period)`

> **前视偏差警告 (Look-Ahead Bias)**
>
> `ann_dt` / `actual_ann_dt` 字段标识公告日期。
> **构建因子/信号时必须按 `ann_dt <= signal_date` 过滤**，
> 否则会使用到当时尚未披露的数据，引入前视偏差。

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/wind/cn_eq_stock_fininfo/is/H/2024.parquet')
signal_date = '20240630'
df_at_D = df[df['ann_dt'] <= signal_date]
```

## 存储

路径: `.cache/wind/cn_eq_stock_fininfo/is/H/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
