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

# BS/MRQ_YOY — MRQ 口径同比增长率

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/wind/cn_eq_stock_fininfo/bs/README|↑ bs]]

## 计算公式

```
MRQ_YOY = (MRQ_curr_year - MRQ_prev_year) / |MRQ_prev_year|
```

- 分母为零时输出 NaN
- 基于 MRQ 原始数据

## 包含字段

共 188 列（含元数据），36 个年份文件

共 180 个数值列（不含元数据）。主要字段：

| 字段名 | 说明 |
|--------|------|
| `monetary_cap` | 货币资金 |
| `tradable_fin_assets` | 交易性金融资产 |
| `notes_rcv` | 应收票据 |
| `acct_rcv` | 应收账款 |
| `prepay` | 预付款项 |
| `inventories` | 存货 |
| `tot_cur_assets` | 流动资产合计 |
| `long_term_eqy_invest` | 长期股权投资 |
| `fix_assets` | 固定资产 |
| `intang_assets` | 无形资产 |
| `goodwill` | 商誉 |
| `tot_non_cur_assets` | 非流动资产合计 |
| `tot_assets` | 资产总计 |
| `st_borrow` | 短期借款 |
| `notes_payable` | 应付票据 |
| `acct_payable` | 应付账款 |
| `tot_cur_liab` | 流动负债合计 |
| `lt_borrow` | 长期借款 |
| `bonds_payable` | 应付债券 |
| `tot_non_cur_liab` | 非流动负债合计 |
| `tot_liab` | 负债合计 |
| `cap_stk` | 股本 |
| `cap_rsrv` | 资本公积 |
| `surplus_rsrv` | 盈余公积 |
| `undistributed_profit` | 未分配利润 |
| `minority_int` | 少数股东权益 |
| `tot_shrhldr_eqy_excl_min_int` | 归母股东权益 |
| `tot_shrhldr_eqy_incl_min_int` | 股东权益合计 |
| `tot_liab_shrhldr_eqy` | 负债和股东权益合计 |

> 完整字段列表请参考 parquet 文件 schema。BS 字段均为时点余额，不做口径衍生（仅 MRQ_YOY）。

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

df = pd.read_parquet('.cache/wind/cn_eq_stock_fininfo/bs/MRQ_YOY/2024.parquet')
signal_date = '20240630'
df_at_D = df[df['ann_dt'] <= signal_date]
```

## 存储

路径: `.cache/wind/cn_eq_stock_fininfo/bs/MRQ_YOY/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
