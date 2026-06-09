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

# IS/H_YOY — H 口径同比增长率

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/wind/cn_eq_stock_fininfo/is/README|↑ is]]

## 计算公式

```
H_YOY = (H_curr_year - H_prev_year) / |H_prev_year|
```

- 分母为零时输出 NaN
- 基于 H 口径衍生数据

## 包含字段

共 39 列（含元数据），35 个年份文件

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

df = pd.read_parquet('.cache/wind/cn_eq_stock_fininfo/is/H_YOY/2024.parquet')
signal_date = '20240630'
df_at_D = df[df['ann_dt'] <= signal_date]
```

## 存储

路径: `.cache/wind/cn_eq_stock_fininfo/is/H_YOY/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
