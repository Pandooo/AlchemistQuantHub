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

# CF/H — 半年度值

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/wind/cn_eq_stock_fininfo/cf/README|↑ cf]]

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

共 34 列（含元数据），30 个年份文件

#### flow_semi (21 列)

| 字段名 | 说明 |
|--------|------|
| `others` | 其他 |
| `net_profit` | 净利润 (补充资料起点) |
| `plus_prov_depr_assets` | 资产减值准备 |
| `depr_fa_coga_dpba` | 固定资产折旧 |
| `amort_intang_assets` | 无形资产摊销 |
| `amort_lt_deferred_exp` | 长期待摊费用摊销 |
| `loss_disp_fiolta` | 处置固定资产等损失 |
| `loss_scr_fa` | 固定资产报废损失 |
| `loss_fv_chg` | 公允价值变动损失 |
| `fin_exp` | 财务费用(补充资料) |
| `invest_loss` | 投资损失 |
| `decr_deferred_inc_tax_assets` | 递延所得税资产减少 |
| `incr_deferred_inc_tax_liab` | 递延所得税负债增加 |
| `decr_inventories` | 存货的减少 |
| `decr_oper_payable` | 经营性应收项目的减少 |
| `incr_oper_payable` | 经营性应付项目的增加 |
| `im_net_cash_flows_oper_act` | 经营活动现金流量净额(间接法) |
| `im_net_incr_cash_cash_equ` | 现金等价物净增加额(间接法) |
| `credit_impairment_loss` | 信用减值损失(补充资料) |
| `right_use_assets_dep` | 使用权资产折旧 |
| `other_accounts` | 其他科目 |

#### balance_semi (2 列)

| 字段名 | 说明 |
|--------|------|
| `end_bal_cash` | 期末现金余额(补充资料) |
| `less_beg_bal_cash` | 期初现金余额(补充资料) |

#### other (1 列)

| 字段名 | 说明 |
|--------|------|
| `spe_bal_netcash_inc` | — |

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

df = pd.read_parquet('.cache/wind/cn_eq_stock_fininfo/cf/H/2024.parquet')
signal_date = '20240630'
df_at_D = df[df['ann_dt'] <= signal_date]
```

## 存储

路径: `.cache/wind/cn_eq_stock_fininfo/cf/H/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
