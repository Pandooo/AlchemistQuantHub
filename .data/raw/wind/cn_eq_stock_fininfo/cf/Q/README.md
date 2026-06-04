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

# CF/Q — 单季度差分

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/wind/cn_eq_stock_fininfo/cf/README|↑ cf]]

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

共 118 列（含元数据），31 个年份文件

#### flow_ytd (50 列)

| 字段名 | 说明 |
|--------|------|
| `net_incr_dep_cob` | 客户存款净增加额 |
| `net_incr_int_handling_chrg` | 收取利息手续费及佣金 |
| `net_incr_loans_other_bank` | 拆出资金净增加额 |
| `net_incr_clients_loan_adv` | 发放贷款净增加额 |
| `net_incr_dep_cbob` | 存放中央银行款项净增加额 |
| `handling_chrg_paid` | 支付手续费及佣金 |
| `net_cash_recp_disp_sobu` | 处置子公司收到的现金 |
| `proc_issue_bonds` | 发行债券收到的现金 |
| `plus_end_bal_cash_equ` | 加:期末现金等价物余额 |
| `less_beg_bal_cash_equ` | 减:期初现金等价物余额 |
| `spe_bal_cash_inflows_oper` | 经营现金流入特殊项目 |
| `spe_bal_cash_outflows_oper` | 经营现金流出特殊项目 |
| `spe_bal_cash_outflows_fnc` | 筹资现金流出特殊项目 |
| `spe_bal_netcash_equ_undir` | 现金等价物净增加-特殊(间接) |
| `tot_bal_netcash_equ_undir` | 现金等价物净增加-差额(间接) |
| `cash_recp_sg_and_rs` | 销售商品收到的现金 |
| `recp_tax_rends` | 收到的税费返还 |
| `other_cash_recp_ral_oper_act` | 收到其他与经营活动有关的现金 |
| `stot_cash_inflows_oper_act` | 经营活动现金流入小计 |
| `cash_pay_goods_purch_serv_rec` | 购买商品支付的现金 |
| `cash_pay_beh_empl` | 支付给职工的现金 |
| `pay_all_typ_tax` | 支付的各项税费 |
| `other_cash_pay_ral_oper_act` | 支付其他与经营活动有关的现金 |
| `stot_cash_outflows_oper_act` | 经营活动现金流出小计 |
| `net_cash_flows_oper_act` | 经营活动现金流量净额 |
| `cash_recp_disp_withdrwl_invest` | 收回投资收到的现金 |
| `cash_recp_return_invest` | 取得投资收益收到的现金 |
| `net_cash_recp_disp_fiolta` | 处置固定资产等收到的现金 |
| `other_cash_recp_ral_inv_act` | 收到其他与投资活动有关的现金 |
| `stot_cash_inflows_inv_act` | 投资活动现金流入小计 |
| `cash_pay_acq_const_fiolta` | 购建固定资产等支付的现金 |
| `cash_paid_invest` | 投资支付的现金 |
| `net_cash_pay_aquis_sobu` | 取得子公司支付的现金 |
| `other_cash_pay_ral_inv_act` | 支付其他与投资活动有关的现金 |
| `stot_cash_outflows_inv_act` | 投资活动现金流出小计 |
| `net_cash_flows_inv_act` | 投资活动现金流量净额 |
| `cash_recp_cap_contrib` | 吸收投资收到的现金 |
| `incl_cash_rec_saims` | 其中:子公司吸收少数股东投资 |
| `cash_recp_borrow` | 取得借款收到的现金 |
| `other_cash_recp_ral_fnc_act` | 收到其他与筹资活动有关的现金 |
| `stot_cash_inflows_fnc_act` | 筹资活动现金流入小计 |
| `cash_prepay_amt_borr` | 偿还债务支付的现金 |
| `cash_pay_dist_dpcp_int_exp` | 分配股利、利润或偿付利息 |
| `incl_dvd_profit_paid_sc_ms` | 其中:子公司支付少数股东股利 |
| `other_cash_pay_ral_fnc_act` | 支付其他与筹资活动有关的现金 |
| `stot_cash_outflows_fnc_act` | 筹资活动现金流出小计 |
| `net_cash_flows_fnc_act` | 筹资活动现金流量净额 |
| `eff_fx_flu_cash` | 汇率变动对现金的影响 |
| `net_incr_cash_cash_equ` | 现金及现金等价物净增加额(主表) |
| `free_cash_flow` | 自由现金流 |

#### flow_semi (21 列)

| 字段名 | 说明 |
|--------|------|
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
| `others` | 其他 |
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

df = pd.read_parquet('.cache/wind/cn_eq_stock_fininfo/cf/Q/2024.parquet')
signal_date = '20240630'
df_at_D = df[df['ann_dt'] <= signal_date]
```

## 存储

路径: `.cache/wind/cn_eq_stock_fininfo/cf/Q/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
