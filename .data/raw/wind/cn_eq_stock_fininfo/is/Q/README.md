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

# IS/Q — 单季度差分

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/wind/cn_eq_stock_fininfo/is/README|↑ is]]

## 计算公式

```
Q1 (report_period.month=3):   Q = MRQ (直接取值)
Q2 (report_period.month=6):   Q = MRQ[0630] - MRQ[0331]
Q3 (report_period.month=9):   Q = MRQ[0930] - MRQ[0630]
Q4 (report_period.month=12):  Q = MRQ[1231] - MRQ[0930]
```

- 仅对 `flow_ytd` 类字段做差分
- `balance` 类字段直接透传 MRQ 原值（不做差分）

## 包含字段

共 110 列（含元数据），37 个年份文件

#### flow_ytd (51 列)

| 字段名 | 说明 |
|--------|------|
| `int_inc` | 利息收入 |
| `net_int_inc` | 利息净收入 |
| `handling_chrg_comm_inc` | 手续费及佣金收入 |
| `net_handling_chrg_comm_inc` | 手续费及佣金净收入 |
| `net_inc_other_ops` | 其他经营净收入 |
| `plus_net_inc_other_bus` | 加:其他业务利润 |
| `other_bus_inc` | 其他业务收入 |
| `plus_net_gain_fx_trans` | 汇兑收益 |
| `less_int_exp` | 利息支出 |
| `less_handling_chrg_comm_exp` | 手续费及佣金支出 |
| `oper_exp` | 营业支出 |
| `other_bus_cost` | 其他业务成本 |
| `net_profit_under_intl_acc_sta` | 国际准则净利润 |
| `end_net_profit` | 终止经营净利润 |
| `amodcost_fin_assets` | 以摊余成本计量金融资产收入 |
| `tot_oper_rev` | 营业总收入 |
| `oper_rev` | 营业收入 |
| `plus_net_gain_chg_fv` | 公允价值变动收益 |
| `plus_net_invest_inc` | 投资收益 |
| `incl_inc_invest_assoc_jv_entp` | 对联营/合营企业投资收益 |
| `tot_oper_cost` | 营业总成本 |
| `less_oper_cost` | 营业成本 |
| `less_taxes_surcharges_ops` | 税金及附加 |
| `less_selling_dist_exp` | 销售费用 |
| `less_gerl_admin_exp` | 管理费用 |
| `less_fin_exp` | 财务费用 |
| `less_impair_loss_assets` | 资产减值损失 |
| `oper_profit` | 营业利润 |
| `plus_non_oper_rev` | 营业外收入 |
| `less_non_oper_exp` | 营业外支出 |
| `tot_profit` | 利润总额 |
| `inc_tax` | 所得税费用 |
| `net_profit_incl_min_int_inc` | 净利润(含少数股东) |
| `net_profit_excl_min_int_inc` | 归属母公司净利润 |
| `minority_int_inc` | 少数股东损益 |
| `other_compreh_inc` | 其他综合收益 |
| `tot_compreh_inc` | 综合收益总额 |
| `tot_compreh_inc_parent_comp` | 归母综合收益 |
| `tot_compreh_inc_min_shrhldr` | 少数股东综合收益 |
| `ebit` | 息税前利润 |
| `net_profit_after_ded_nr_lp` | 扣非净利润 |
| `s_fa_eps_basic` | 基本每股收益 |
| `s_fa_eps_diluted` | 稀释每股收益 |
| `other_income` | 其他收益 |
| `asset_disposal_income` | 资产处置收益 |
| `continued_net_profit` | 持续经营净利润 |
| `credit_impairment_loss` | 信用减值损失(补充资料) |
| `rd_expense` | 研发费用 |
| `stmnote_finexp` | 财务费用(附注) |
| `fin_exp_int_inc` | 财务费用-利息收入 |
| `tot_oper_cost2` | 营业总成本(含特殊调整) |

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

df = pd.read_parquet('.cache/wind/cn_eq_stock_fininfo/is/Q/2024.parquet')
signal_date = '20240630'
df_at_D = df[df['ann_dt'] <= signal_date]
```

## 存储

路径: `.cache/wind/cn_eq_stock_fininfo/is/Q/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
