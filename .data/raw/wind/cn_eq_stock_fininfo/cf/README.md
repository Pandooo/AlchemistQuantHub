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

# CF — 现金流量表 (Cash Flow Statement)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]

来源表: `AShareCashFlow`

现金流量类科目。直接法主表为年初累计，补充资料（间接法）仅 H1/Annual 有值。

## 可用口径

| 口径 | 类型 | 说明 |
|------|------|------|
| MRQ | 原始 | 原始报表值。IS/CF 为年初至今累计（flow_ytd）或半年度（flow_semi），BS 为时点余额。 |
| Q | 衍生 | 单季度值。仅含 `flow_ytd` 类字段，通过相邻季度 MRQ 差分得到。`balance` 类字段透传 MRQ 原值。 |
| TTM | 衍生 | 滚动12个月 (Trailing Twelve Months)。仅含 `flow_ytd` 类字段。12-31 报告期直接取 MRQ 全年值。 |
| H | 衍生 | 半年度值。含 `flow_semi` + `balance_semi` 类字段。仅输出 06-30 和 12-31 两个报告期。 |
| Q_YOY | 衍生 | Q 口径同比增长率。`(Q_curr_year - Q_prev_year) / |Q_prev_year|`，分母为零时输出 NaN。 |
| MRQ_YOY | 衍生 | MRQ 口径同比增长率。`(MRQ_curr_year - MRQ_prev_year) / |MRQ_prev_year|`。 |
| TTM_YOY | 衍生 | TTM 口径同比增长率。`(TTM_curr_year - TTM_prev_year) / |TTM_prev_year|`。 |
| H_YOY | 衍生 | H 口径同比增长率。`(H_curr_year - H_prev_year) / |H_prev_year|`。 |

### 字段 → 口径路由

| 字段类型 | 参与口径 | 字段数 |
|----------|---------|--------|
| flow_ytd | Q, TTM, Q_YOY, MRQ_YOY, TTM_YOY | 50 |
| flow_semi | H, H_YOY | 21 |
| balance | Q (透传), TTM (透传) | 2 |
| balance_semi | H (透传) | 2 |
| exclude | — (不参与计算) | 35 |

### 字段统计

共 110 个字段（不含元数据）: balance=2, balance_semi=2, exclude=35, flow_semi=21, flow_ytd=50

> **前视偏差警告 (Look-Ahead Bias)**
>
> `ann_dt` / `actual_ann_dt` 字段标识公告日期。
> **构建因子/信号时必须按 `ann_dt <= signal_date` 过滤**，
> 否则会使用到当时尚未披露的数据，引入前视偏差。

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/wind/cn_eq_stock_fininfo/cf/Q/2024.parquet')
signal_date = '20240630'
df_at_D = df[df['ann_dt'] <= signal_date]
```

详细字段列表见各口径子目录的 README。
