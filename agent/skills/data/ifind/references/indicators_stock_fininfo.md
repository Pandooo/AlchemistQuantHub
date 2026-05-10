# A股财务报表指标映射 (THS_DS / date_sequence)

> 来源: index_tree/list_by_seq API 递归提取
> 发现日期: 2026-04-01
> 完整JSON: skills/ifind/references/fininfo_indicators_tree.json

## API 调用格式

```json
POST /date_sequence
{
  "codes": "600519.SH,000001.SZ,...",
  "indipara": [
    {"indicator": "ths_currency_fund_stock", "indiparams": ["", "1"]},
    {"indicator": "ths_total_assets_stock", "indiparams": ["", "1"]},
    {"indicator": "ths_statement_format_stock", "indiparams": [""]}
  ],
  "startdate": "2024-12-31",
  "enddate": "2024-12-31",
  "functionpara": {"Fill": "Blank"}
}
```

**关键**: 使用 `indipara` 数组格式 (非 `indicators` 字符串)，`startdate=enddate` 单日期切片。

## 参数规则

| 参数组合 | indiparams | 说明 | 适用指标数 |
|---------|-----------|------|----------|
| D+C+UNIT | ["", "1"] | 报告期(空)+报表类型(1=合并)+单位(默认) | 大部分财务指标 |
| D only | [""] | 仅报告期 | 报表格式、披露日期 |
| Y1+LT+C+UNIT | ["", "1"] | 特殊参数组合 | 部分保险/券商指标 |

> 报表类型: 1=合并报表, 2=母公司报表

## 指标数量汇总

| 报表 | 一般企业 | 商业银行 | 证券公司 | 保险公司 | 去重合计 |
|------|---------|---------|---------|---------|---------|
| 资产负债表 | 135 | 80 | 88 | 109 | 179 |
| 利润表 | 82 | 67 | 68 | 86 | 109 |
| 现金流量表 | 110 | 94 | 99 | 110 | 126 |
| 根级 | - | - | - | - | 5 |

## 额度预算（每日期切片, ~5000只A股, chunk=50 模式）

| Layer | 指标数 | Chunks | dataVol | 月额度占比(5M) |
|-------|-------|--------|---------|--------------|
| BS | 186 | 4 | 966,100 | 19.3% |
| IS | 105 | 3 | 545,370 | 10.9% |
| CF | 123 | 3 | 639,462 | 12.8% |
| Meta | 3 | 1 | 15,582 | 0.3% |
| **三张表合计** | **417** | **11** | **~2.17M** | **43.3%** |
| 报表附注 | 1193 | ~24 | ~6.2M | 124% |

**实测**(2026-04-01): 单日期 2025-12-31, 5194只, 三张表+meta = 2,166,484 dataVol
**注意**: 周额度 5M, 约可完成 2.3 个日期切片/周 (仅三张表)

## 一般企业 — 资产负债表

| 中文名 | API代码 | 数据类型 | 参数 |
|--------|--------|---------|------|
| 货币资金 | `ths_currency_fund_stock` | DT_DOUBLE | D+C+UNIT |
| 结算备付金 | `ths_settle_reserves_stock` | DT_DOUBLE | D+C+UNIT |
| 拆出资金 | `ths_lending_fund_stock` | DT_DOUBLE | D+C+UNIT |
| 交易性金融资产 | `ths_tradable_fnncl_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 衍生金融资产 | `ths_derivative_fnncl_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 应收票据 | `ths_bill_receivable_stock` | DT_DOUBLE | D+C+UNIT |
| 应收账款 | `ths_account_receivable_stock` | DT_DOUBLE | D+C+UNIT |
| 应收票据及应收账款 | `ths_bill_and_account_receivable_stock` | DT_DOUBLE | D+C+UNIT |
| 应收款项融资 | `ths_receivable_financing_stock` | DT_DOUBLE | D+C+UNIT |
| 预付款项 | `ths_prepays_stock` | DT_DOUBLE | D+C+UNIT |
| 应收保费 | `ths_premium_receivable_stock` | DT_DOUBLE | D+C+UNIT |
| 应收分保账款 | `ths_rein_account_receivable_stock` | DT_DOUBLE | D+C+UNIT |
| 应收分保合同准备金 | `ths_rein_contract_reserve_stock` | DT_DOUBLE | D+C+UNIT |
| 应收利息 | `ths_interest_receivable_stock` | DT_DOUBLE | D+C+UNIT |
| 应收股利 | `ths_dividend_receivable_stock` | DT_DOUBLE | D+C+UNIT |
| 其他应收款 | `ths_other_receivables_stock` | DT_DOUBLE | D+C+UNIT |
| 其他应收款合计 | `ths_other_receivables_sum_stock` | DT_DOUBLE | D+C+UNIT |
| 买入返售金融资产 | `ths_buy_resale_fnncl_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 存货 | `ths_inventory_stock` | DT_DOUBLE | D+C+UNIT |
| 存货：数据资源 | `ths_inventory_data_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 合同资产 | `ths_contract_asset_stock` | DT_DOUBLE | D+C+UNIT |
| 持有待售资产 | `ths_divided_into_asset_for_sale_stock` | DT_DOUBLE | D+C+UNIT |
| 一年内到期的非流动资产 | `ths_noncurrent_asset_due_within1y_stock` | DT_DOUBLE | D+C+UNIT |
| 其他流动资产 | `ths_other_cunrren_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 流动资产差额(特殊报表科目) | `ths_flow_assets_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 流动资产差额(合计平衡科目) | `ths_flow_assets_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 流动资产合计 | `ths_total_current_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 发放贷款及垫款 | `ths_loans_and_payments_stock` | DT_DOUBLE | D+C+UNIT |
| 以摊余成本计量的金融资产 | `ths_fa_calc_by_amortized_cost_stock` | DT_DOUBLE | D+C+UNIT |
| 以公允价值计量且其变动计入其他综合收益的金融资产 | `ths_other_compre_fa_by_fv_stock` | DT_DOUBLE | D+C+UNIT |
| 可供出售金融资产 | `ths_saleable_finacial_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 持有至到期投资 | `ths_held_to_maturity_invest_stock` | DT_DOUBLE | D+C+UNIT |
| 债权投资 | `ths_debt_right_invest_stock` | DT_DOUBLE | D+C+UNIT |
| 其他债权投资 | `ths_other_debt_right_invest_stock` | DT_DOUBLE | D+C+UNIT |
| 长期应收款 | `ths_lt_receivable_stock` | DT_DOUBLE | D+C+UNIT |
| 长期股权投资 | `ths_lt_equity_invest_stock` | DT_DOUBLE | D+C+UNIT |
| 其他权益工具投资 | `ths_other_ei_invest_stock` | DT_DOUBLE | D+C+UNIT |
| 其他非流动金融资产 | `ths_other_uncurrent_fa_stock` | DT_DOUBLE | D+C+UNIT |
| 投资性房地产 | `ths_invest_property_stock` | DT_DOUBLE | D+C+UNIT |
| 固定资产 | `ths_fixed_asset_stock` | DT_DOUBLE | D+C+UNIT |
| 固定资产清理 | `ths_fixed_assets_disposal_stock` | DT_DOUBLE | D+C+UNIT |
| 固定资产合计 | `ths_fixed_asset_sum_stock` | DT_DOUBLE | D+C+UNIT |
| 在建工程 | `ths_construction_in_process_stock` | DT_DOUBLE | D+C+UNIT |
| 工程物资 | `ths_project_goods_and_material_stock` | DT_DOUBLE | D+C+UNIT |
| 在建工程合计 | `ths_construction_in_process_sum_stock` | DT_DOUBLE | D+C+UNIT |
| 生产性生物资产 | `ths_productive_biological_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 油气资产 | `ths_oil_and_gas_asset_stock` | DT_DOUBLE | D+C+UNIT |
| 使用权资产 | `ths_right_of_use_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 无形资产 | `ths_intangible_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 无形资产：数据资源 | `ths_intangible_asset_data_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 开发支出 | `ths_dev_expenditure_stock` | DT_DOUBLE | D+C+UNIT |
| 开发支出：数据资源 | `ths_dev_expenditure_data_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 商誉 | `ths_goodwill_stock` | DT_DOUBLE | D+C+UNIT |
| 长期待摊费用 | `ths_lt_deferred_expense_stock` | DT_DOUBLE | D+C+UNIT |
| 递延所得税资产 | `ths_dt_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 其他非流动资产 | `ths_othr_noncurrent_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 非流动资产差额(特殊报表科目) | `ths_noncurrent_assets_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 非流动资产差额(合计平衡科目) | `ths_noncurrent_assets_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 非流动资产合计 | `ths_total_noncurrent_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 资产差额(特殊报表科目) | `ths_asset_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 资产差额(合计平衡科目) | `ths_asset_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 资产总计 | `ths_total_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 短期借款 | `ths_st_borrow_stock` | DT_DOUBLE | D+C+UNIT |
| 向中央银行借款 | `ths_loan_from_central_bank_stock` | DT_DOUBLE | D+C+UNIT |
| 吸收存款及同业存放 | `ths_saving_and_interbank_deposit_stock` | DT_DOUBLE | D+C+UNIT |
| 拆入资金 | `ths_borrowing_funds_stock` | DT_DOUBLE | D+C+UNIT |
| 交易性金融负债 | `ths_tradable_fnncl_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 衍生金融负债 | `ths_derivative_fnncl_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 应付票据 | `ths_bill_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 应付账款 | `ths_accounts_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 应付票据及应付账款 | `ths_bill_and_account_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 预收款项 | `ths_advance_payment_stock` | DT_DOUBLE | D+C+UNIT |
| 合同负债 | `ths_contract_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 卖出回购金融资产款 | `ths_fnncl_assets_sold_for_repur_stock` | DT_DOUBLE | D+C+UNIT |
| 应付手续费及佣金 | `ths_charge_and_commi_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 应付职工薪酬 | `ths_payroll_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 应交税费 | `ths_tax_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 应付利息 | `ths_interest_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 应付股利 | `ths_dividend_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 其他应付款 | `ths_other_payables_stock` | DT_DOUBLE | D+C+UNIT |
| 其他应付款合计 | `ths_other_payables_sum_stock` | DT_DOUBLE | D+C+UNIT |
| 应付分保账款 | `ths_rein_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 保险合同准备金 | `ths_insurance_contract_reserve_stock` | DT_DOUBLE | D+C+UNIT |
| 代理买卖证券款 | `ths_acting_td_sec_stock` | DT_DOUBLE | D+C+UNIT |
| 代理承销证券款 | `ths_act_underwriting_sec_stock` | DT_DOUBLE | D+C+UNIT |
| 持有待售负债 | `ths_divided_into_liab_for_sale_stock` | DT_DOUBLE | D+C+UNIT |
| 一年内到期的非流动负债 | `ths_noncurrent_liab_due_in1y_stock` | DT_DOUBLE | D+C+UNIT |
| 递延收益-流动负债 | `ths_differed_income_current_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 应付短期债券 | `ths_st_bond_payable_new_stock` | DT_DOUBLE | D+C+UNIT |
| 其他流动负债 | `ths_other_current_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 流动负债差额(特殊报表科目) | `ths_flow_debt_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 流动负债差额(合计平衡科目) | `ths_flow_debt_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 流动负债合计 | `ths_total_current_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 长期借款 | `ths_lt_loan_stock` | DT_DOUBLE | D+C+UNIT |
| 应付债券 | `ths_bond_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 应付债券：永续债 | `ths_perpetual_capital_sec_stock` | DT_DOUBLE | D+C+UNIT |
| 应付债券：优先股 | `ths_preferred_stock` | DT_DOUBLE | D+C+UNIT |
| 租赁负债 | `ths_lease_libilities_stock` | DT_DOUBLE | D+C+UNIT |
| 长期应付款 | `ths_lt_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 专项应付款 | `ths_special_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 长期应付款合计 | `ths_lt_payable_sum_stock` | DT_DOUBLE | D+C+UNIT |
| 长期应付职工薪酬 | `ths_lt_staff_salary_payable_stock` | DT_DOUBLE | D+C+UNIT |
| 预计负债 | `ths_estimated_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 递延所得税负债 | `ths_dt_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 递延收益-非流动负债 | `ths_differed_incomencl_stock` | DT_DOUBLE | D+C+UNIT |
| 其他非流动负债 | `ths_othr_noncurrent_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 非流动负债差额(特殊报表科目) | `ths_noncurrent_liab_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 非流动负债差额(合计平衡科目) | `ths_noncurrent_liab_diff_sbi_stock` | DT_DOUBLE | D+C+UNIT |
| 非流动负债合计 | `ths_total_noncurrent_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 负债差额(特殊报表科目) | `ths_liab_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 负债差额(合计平衡科目) | `ths_liab_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 负债合计 | `ths_total_liab_stock` | DT_DOUBLE | D+C+UNIT |
| 实收资本(或股本) | `ths_actual_received_capital_stock` | DT_DOUBLE | D+C+UNIT |
| 资本公积 | `ths_capital_reserve_stock` | DT_DOUBLE | D+C+UNIT |
| 库存股 | `ths_treasury_stock_stock` | DT_DOUBLE | D+C+UNIT |
| 其他综合收益 | `ths_bs_other_compre_income_stock` | DT_DOUBLE | D+C+UNIT |
| 其他权益工具 | `ths_other_equity_instruments_stock` | DT_DOUBLE | D+C+UNIT |
| 其他权益工具：优先股 | `ths_preferred_shares_stock` | DT_DOUBLE | D+C+UNIT |
| 其他权益工具：永续债 | `ths_perpetual_capital_sec_shares_stock` | DT_DOUBLE | D+C+UNIT |
| 专项储备 | `ths_appropriative_reserve_stock` | DT_DOUBLE | D+C+UNIT |
| 盈余公积 | `ths_earned_surplus_stock` | DT_DOUBLE | D+C+UNIT |
| 一般风险准备 | `ths_general_risk_provision_stock` | DT_DOUBLE | D+C+UNIT |
| 未分配利润 | `ths_undstrbtd_profit_stock` | DT_DOUBLE | D+C+UNIT |
| 外币报表折算差额 | `ths_frgn_currency_convert_diff_stock` | DT_DOUBLE | D+C+UNIT |
| 未确认的投资损失 | `unconfirmed_invest_loss_bs` | DT_DOUBLE | D+C+UNIT |
| 归属于母公司股东权益差额(特殊报表科目) | `ths_total_equity_atoopc_diff_spe_stock` | DT_DOUBLE | D+C+UNIT |
| 归属于母公司股东权益差额(合计平衡科目) | `ths_total_equity_atoopc_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 归属于母公司所有者权益合计 | `ths_total_equity_atoopc_stock` | DT_DOUBLE | D+C+UNIT |
| 少数股东权益 | `ths_minority_equity_stock` | DT_DOUBLE | D+C+UNIT |
| 股东权益差额(特殊报表科目) | `ths_holder_equity_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 股东权益差额(合计平衡科目) | `ths_equity_right_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 所有者权益合计 | `ths_total_owner_equity_stock` | DT_DOUBLE | D+C+UNIT |
| 负债及股东权益差额(特殊报表科目) | `ths_liab_and_equity_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 负债及股东权益差额(合计平衡科目) | `ths_liab_and_equity_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 负债和所有者权益总计 | `ths_total_liab_and_owner_equity_stock` | DT_DOUBLE | D+C+UNIT |

## 一般企业 — 利润表

| 中文名 | API代码 | 数据类型 | 参数 |
|--------|--------|---------|------|
| 营业总收入 | `ths_operating_total_revenue_stock` | DT_DOUBLE | D+C+UNIT |
| 营业收入 | `ths_revenue_stock` | DT_DOUBLE | D+C+UNIT |
| 利息收入 | `ths_interest_income_stock` | DT_DOUBLE | D+C+UNIT |
| 已赚保费 | `ths_earned_premium_stock` | DT_DOUBLE | D+C+UNIT |
| 手续费及佣金收入 | `ths_fee_and_commi_income_stock` | DT_DOUBLE | D+C+UNIT |
| 营业总收入差额(特殊报表科目) | `ths_operating_revenuediff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 营业总收入差额(合计平衡科目) | `ths_operating_revenuediff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 营业总成本 | `ths_operating_total_cost_stock` | DT_DOUBLE | D+C+UNIT |
| 营业总成本2 | `ths_operating_cost_2_stock` | DT_DOUBLE | D+C+UNIT |
| 营业成本 | `ths_operating_cost_stock` | DT_DOUBLE | D+C+UNIT |
| 利息支出 | `ths_interest_payout_stock` | DT_DOUBLE | D+C+UNIT |
| 手续费及佣金支出 | `ths_charge_and_commi_expenses_stock` | DT_DOUBLE | D+C+UNIT |
| 退保金 | `ths_refunded_premium_stock` | DT_DOUBLE | D+C+UNIT |
| 赔付支出净额 | `ths_compensate_net_pay_stock` | DT_DOUBLE | D+C+UNIT |
| 提取保险合同准备金净额 | `ths_extract_ic_reserve_net_amt_stock` | DT_DOUBLE | D+C+UNIT |
| 保单红利支出 | `ths_commi_on_insurance_policy_stock` | DT_DOUBLE | D+C+UNIT |
| 分保费用 | `ths_rein_expenditure_stock` | DT_DOUBLE | D+C+UNIT |
| 税金及附加 | `ths_operating_taxes_and_surcharge_stock` | DT_DOUBLE | D+C+UNIT |
| 销售费用 | `ths_sales_fee_stock` | DT_DOUBLE | D+C+UNIT |
| 管理费用 | `ths_manage_fee_stock` | DT_DOUBLE | D+C+UNIT |
| 研发费用 | `ths_rad_cost_sum_stock` | DT_DOUBLE | D+C+UNIT |
| 财务费用 | `ths_financing_expenses_stock` | DT_DOUBLE | D+C+UNIT |
| 财务费用：利息费用 | `ths_finance_cost_interest_fee_stock` | DT_DOUBLE | D+C+UNIT |
| 财务费用：利息收入 | `ths_fc_interest_income_stock` | DT_DOUBLE | D+C+UNIT |
| 资产减值损失 | `ths_asset_impairment_loss_stock` | DT_DOUBLE | D+C+UNIT |
| 资产减值损失(公布值) | `ths_asset_impairment_loss_publish_stock` | DT_DOUBLE | D+C+UNIT |
| 信用减值损失 | `ths_credit_impairment_loss_stock` | DT_DOUBLE | D+C+UNIT |
| 信用减值损失(公布值) | `ths_credit_impairment_loss_publish_stock` | DT_DOUBLE | D+C+UNIT |
| 营业总成本差额(特殊报表科目) | `ths_operating_cost_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 营业总成本差额(合计平衡科目) | `ths_operating_cost_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 公允价值变动收益 | `ths_fv_chg_income_stock` | DT_DOUBLE | D+C+UNIT |
| 投资收益 | `ths_invest_income_stock` | DT_DOUBLE | D+C+UNIT |
| 投资收益：对联营企业和合营企业的投资收益 | `ths_ii_from_jc_etc_stock` | DT_DOUBLE | D+C+UNIT |
| 投资收益：以摊余成本计量的金融资产终止确认收益 | `ths_amortized_cost_fnncl_ass_cfrm_stock` | DT_DOUBLE | D+C+UNIT |
| 净敞口套期收益 | `ths_net_open_hedge_income_stock` | DT_DOUBLE | D+C+UNIT |
| 汇兑收益 | `ths_exchange_gain_stock` | DT_DOUBLE | D+C+UNIT |
| 资产处置收益 | `ths_asset_disposal_gain_stock` | DT_DOUBLE | D+C+UNIT |
| 其他收益 | `ths_other_income_stock` | DT_DOUBLE | D+C+UNIT |
| 营业利润差额(特殊报表科目) | `ths_op_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 营业利润差额(合计平衡科目) | `ths_op_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 营业利润 | `ths_op_stock` | DT_DOUBLE | D+C+UNIT |
| 营业外收入 | `ths_non_operating_income_stock` | DT_DOUBLE | D+C+UNIT |
| 营业外收入：非流动资产处置利得 | `ths_noncurrent_asset_dispose_gain_stock` | DT_DOUBLE | D+C+UNIT |
| 营业外支出 | `ths_nonoperating_cost_stock` | DT_DOUBLE | D+C+UNIT |
| 营业外支出：非流动资产处置损失 | `ths_noncurrent_asset_dispose_loss_stock` | DT_DOUBLE | D+C+UNIT |
| 利润总额差额(特殊报表科目) | `ths_total_profit_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 利润总额差额(合计平衡科目) | `ths_total_profit_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 利润总额 | `ths_total_profit_stock` | DT_DOUBLE | D+C+UNIT |
| 未确认投资损失 | `unconfirmed_invest_loss_is` | DT_DOUBLE | D+C+UNIT |
| 所得税费用 | `ths_income_tax_cost_stock` | DT_DOUBLE | D+C+UNIT |
| 净利润差额(特殊报表科目) | `ths_np_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 净利润差额(合计平衡科目) | `ths_np_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 净利润 | `ths_np_stock` | DT_DOUBLE | D+C+UNIT |
| (一)持续经营净利润 | `ths_continued_operating_np_stock` | DT_DOUBLE | D+C+UNIT |
| (二)终止经营净利润 | `ths_stop_operating_np_stock` | DT_DOUBLE | D+C+UNIT |
| 归属于母公司所有者的净利润 | `ths_np_atoopc_stock` | DT_DOUBLE | D+C+UNIT |
| 少数股东损益 | `ths_minority_gal_stock` | DT_DOUBLE | D+C+UNIT |
| 基本每股收益 | `ths_basic_eps_stock` | DT_DOUBLE | D+C+UNIT |
| 稀释每股收益 | `ths_dlt_earnings_per_share_stock` | DT_DOUBLE | D+C+UNIT |
| 其他综合收益 | `ths_other_compre_income_stock` | DT_DOUBLE | D+C+UNIT |
| 归属母公司所有者的其他综合收益 | `ths_othrcompre_income_atoopc_stock` | DT_DOUBLE | D+C+UNIT |
| 以后不能重分类进损益的其他综合收益 | `ths_cannt_reclass_to_gal_stock` | DT_DOUBLE | D+C+UNIT |
| 重新计量设定受益计划净负债或净资产的变动 | `ths_asset_change_due_to_remeasure_stock` | DT_DOUBLE | D+C+UNIT |
| 权益法下在被投资单位不能重分类进损益的其他综合收益中享有的份额 | `ths_cannt_reclass_gal_equity_law_stock` | DT_DOUBLE | D+C+UNIT |
| 其他以后不能重分类进损益 | `ths_other_not_reclass_to_gal_stock` | DT_DOUBLE | D+C+UNIT |
| 其他权益工具投资公允价值变动 | `ths_other_equity_invest_fvc_stock` | DT_DOUBLE | D+C+UNIT |
| 企业自身信用风险公允价值变动 | `ths_corp_credit_risk_fvc_stock` | DT_DOUBLE | D+C+UNIT |
| 以后将重分类进损益的其他综合收益 | `ths_reclass_to_gal_stock` | DT_DOUBLE | D+C+UNIT |
| 权益法下在被投资单位以后将重分类进损益的其他综合收益中享有的份额 | `ths_reclass_togal_in_equity_law_stock` | DT_DOUBLE | D+C+UNIT |
| 可供出售金融资产公允价值变动损益 | `ths_saleable_fv_chg_gal_stock` | DT_DOUBLE | D+C+UNIT |
| 持有至到期投资重分类为可供出售金融资产损益 | `ths_reclass_and_salable_gal_stock` | DT_DOUBLE | D+C+UNIT |
| 现金流量套期损益的有效部分 | `ths_cf_hedging_gal_valid_part_stock` | DT_DOUBLE | D+C+UNIT |
| 外币财务报表折算差额 | `ths_fc_convert_diff_stock` | DT_DOUBLE | D+C+UNIT |
| 其他以后将重分类进损益 | `ths_other_reclass_to_gal_stock` | DT_DOUBLE | D+C+UNIT |
| 其他债权投资公允价值变动 | `ths_other_debt_right_invest_fvc_stock` | DT_DOUBLE | D+C+UNIT |
| 金融资产重分类计入其他综合收益的金额 | `ths_fa_reclassi_amt_stock` | DT_DOUBLE | D+C+UNIT |
| 其他债权投资信用减值准备 | `ths_other_debt_right_invest_ir_stock` | DT_DOUBLE | D+C+UNIT |
| 现金流量套期储备 | `ths_cash_flow_hedge_reserve_stock` | DT_DOUBLE | D+C+UNIT |
| 归属于少数股东的其他综合收益 | `ths_othrcompre_income_atms_stock` | DT_DOUBLE | D+C+UNIT |
| 综合收益总额 | `ths_total_compre_income_stock` | DT_DOUBLE | D+C+UNIT |
| 归属于母公司股东的综合收益总额 | `ths_total_compre_income_atsopc_stock` | DT_DOUBLE | D+C+UNIT |
| 归属于少数股东的综合收益总额 | `ths_total_compre_income_atms_stock` | DT_DOUBLE | D+C+UNIT |

## 一般企业 — 现金流量表

| 中文名 | API代码 | 数据类型 | 参数 |
|--------|--------|---------|------|
| 销售商品、提供劳务收到的现金 | `ths_cash_received_of_sales_service_stock` | DT_DOUBLE | D+C+UNIT |
| 客户存款和同业存放款项净增加额 | `ths_deposit_and_interbank_net_add_stock` | DT_DOUBLE | D+C+UNIT |
| 向中央银行借款净增加额 | `ths_borrowing_net_add_central_bank_stock` | DT_DOUBLE | D+C+UNIT |
| 向其他金融机构拆入资金净增加额 | `ths_lending_net_add_other_org_stock` | DT_DOUBLE | D+C+UNIT |
| 收到原保险合同保费取得的现金 | `ths_cash_received_from_orig_ic_stock` | DT_DOUBLE | D+C+UNIT |
| 收到再保业务现金净额 | `ths_net_cash_received_from_rein_stock` | DT_DOUBLE | D+C+UNIT |
| 保户储金及投资款净增加额 | `ths_naaassured_saving_and_invest_stock` | DT_DOUBLE | D+C+UNIT |
| 处置以公允价值计量且其变动计入当期损益的金融资产净增加额 | `ths_naa_of_disposal_fnncl_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 收取利息、手续费及佣金的现金 | `ths_cash_received_of_interest_etc_stock` | DT_DOUBLE | D+C+UNIT |
| 拆入资金净增加额 | `ths_borrowing_net_increase_amt_stock` | DT_DOUBLE | D+C+UNIT |
| 回购业务资金净增加额 | `ths_net_add_in_repur_capital_stock` | DT_DOUBLE | D+C+UNIT |
| 收到的税费返还 | `ths_refund_of_tax_and_levies_stock` | DT_DOUBLE | D+C+UNIT |
| 收到其他与经营活动有关的现金 | `ths_cash_received_of_other_oa_stock` | DT_DOUBLE | D+C+UNIT |
| 经营活动现金流入差额(特殊报表科目) | `ths_oa_cash_inflow_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 经营活动现金流入差额(合计平衡科目) | `ths_oa_cash_inflow_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 经营活动现金流入小计 | `ths_sub_total_of_ci_from_oa_stock` | DT_DOUBLE | D+C+UNIT |
| 购买商品、接受劳务支付的现金 | `ths_goods_buy_and_service_cash_pay_stock` | DT_DOUBLE | D+C+UNIT |
| 客户贷款及垫款净增加额 | `ths_loan_and_advancenet_add_stock` | DT_DOUBLE | D+C+UNIT |
| 存放中央银行和同业款项净增加额 | `ths_naa_of_cb_and_interbank_stock` | DT_DOUBLE | D+C+UNIT |
| 支付原保险合同赔付款项的现金 | `ths_cash_of_orig_ic_indemnity_stock` | DT_DOUBLE | D+C+UNIT |
| 支付利息、手续费及佣金的现金 | `ths_cash_paid_for_interests_etc_stock` | DT_DOUBLE | D+C+UNIT |
| 支付保单红利的现金 | `ths_cash_paid_for_pd_stock` | DT_DOUBLE | D+C+UNIT |
| 拆出资金净增加额 | `ths_lending_funds_net_increase_stock` | DT_DOUBLE | D+C+UNIT |
| 向其他金融机构拆出资金净增加额 | `ths_lend_to_other_finins_net_incre_stock` | DT_DOUBLE | D+C+UNIT |
| 支付给职工以及为职工支付的现金 | `ths_cash_paid_to_staff_etc_stock` | DT_DOUBLE | D+C+UNIT |
| 支付的各项税费 | `ths_payments_of_all_taxes_stock` | DT_DOUBLE | D+C+UNIT |
| 支付其他与经营活动有关的现金 | `ths_other_cash_paid_related_to_oa_stock` | DT_DOUBLE | D+C+UNIT |
| 经营活动现金流出差额(特殊报表科目) | `ths_oa_cash_outflow_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 经营活动现金流出差额(合计平衡科目) | `ths_oa_cash_outflow_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 经营活动现金流出小计 | `ths_sub_total_of_cos_from_oa_stock` | DT_DOUBLE | D+C+UNIT |
| 经营活动产生的现金流量净额差额(特殊报表科目) | `ths_ncf_diff_of_oa_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 经营活动产生的现金流量净额差额(合计平衡科目) | `ths_ncf_diff_of_oa_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 经营活动产生的现金流量净额 | `ths_ncf_from_oa_stock` | DT_DOUBLE | D+C+UNIT |
| 收回投资收到的现金 | `ths_cash_received_of_dspsl_invest_stock` | DT_DOUBLE | D+C+UNIT |
| 取得投资收益收到的现金 | `ths_invest_income_cash_received_stock` | DT_DOUBLE | D+C+UNIT |
| 处置固定资产、无形资产和其他长期资产收回的现金净额 | `ths_net_cash_of_disposal_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 处置子公司及其他营业单位收到的现金净额 | `ths_net_cash_of_disposal_branch_stock` | DT_DOUBLE | D+C+UNIT |
| 收到其他与投资活动有关的现金 | `ths_cash_received_of_other_fa_stock` | DT_DOUBLE | D+C+UNIT |
| 投资活动现金流入差额(特殊报表科目) | `ths_ia_cash_inflow_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 投资活动现金流入差额(合计平衡科目) | `ths_ia_cash_inflow_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 投资活动现金流入小计 | `ths_sub_total_of_ci_from_ia_stock` | DT_DOUBLE | D+C+UNIT |
| 购建固定资产、无形资产和其他长期资产支付的现金 | `ths_cash_paid_for_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 投资支付的现金 | `ths_invest_paid_cash_stock` | DT_DOUBLE | D+C+UNIT |
| 质押贷款净增加额 | `ths_net_add_in_pledge_loans_stock` | DT_DOUBLE | D+C+UNIT |
| 取得子公司及其他营业单位支付的现金净额 | `ths_net_cash_amt_from_branch_stock` | DT_DOUBLE | D+C+UNIT |
| 支付其他与投资活动有关的现金 | `ths_other_cash_paid_related_to_ia_stock` | DT_DOUBLE | D+C+UNIT |
| 投资活动现金流出差额(特殊报表科目) | `ths_ia_cash_outflow_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 投资活动现金流出差额(合计平衡科目) | `ths_ia_cash_outflow_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 投资活动现金流出小计 | `ths_sub_total_of_cos_from_ia_stock` | DT_DOUBLE | D+C+UNIT |
| 投资活动产生的现金流量净额差额(特殊报表科目) | `ths_ncf_diff_from_ia_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 投资活动产生的现金流量净额差额(合计平衡科目) | `ths_ncf_diff_from_ia_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 投资活动产生的现金流量净额 | `ths_ncf_from_ia_stock` | DT_DOUBLE | D+C+UNIT |
| 吸收投资收到的现金 | `ths_cash_received_of_absorb_invest_stock` | DT_DOUBLE | D+C+UNIT |
| 子公司吸收少数股东投资收到的现金 | `ths_cr_from_minority_holders_stock` | DT_DOUBLE | D+C+UNIT |
| 取得借款收到的现金 | `ths_cash_received_of_borrowing_stock` | DT_DOUBLE | D+C+UNIT |
| 发行债券收到的现金 | `ths_cash_received_from_bond_issue_stock` | DT_DOUBLE | D+C+UNIT |
| 收到其他与筹资活动有关的现金 | `ths_cash_received_of_othr_fa_stock` | DT_DOUBLE | D+C+UNIT |
| 筹资活动现金流入差额(特殊报表科目) | `ths_fa_cash_in_flow_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 筹资活动现金流入差额(合计平衡科目) | `ths_fa_cash_in_flow_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 筹资活动现金流入小计 | `ths_sub_total_of_ci_from_fa_stock` | DT_DOUBLE | D+C+UNIT |
| 偿还债务支付的现金 | `ths_cash_pay_for_debt_stock` | DT_DOUBLE | D+C+UNIT |
| 分配股利、利润或偿付利息支付的现金 | `ths_cash_paid_of_distribution_stock` | DT_DOUBLE | D+C+UNIT |
| 子公司支付给少数股东的股利、利润 | `ths_dap_paid_to_minority_holder_stock` | DT_DOUBLE | D+C+UNIT |
| 支付其他与筹资活动有关的现金 | `ths_othrcash_paid_relating_to_fa_stock` | DT_DOUBLE | D+C+UNIT |
| 筹资活动现金流出差额(特殊报表科目) | `ths_fa_cash_out_flow_diff_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 筹资活动现金流出差额(合计平衡科目) | `ths_fa_cash_out_flow_diff_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 筹资活动现金流出小计 | `ths_sub_total_of_cos_from_fa_stock` | DT_DOUBLE | D+C+UNIT |
| 筹资活动产生的现金流量净额差额(特殊报表科目) | `ths_ncf_diff_from_fa_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 筹资活动产生的现金流量净额差额(合计平衡科目) | `ths_ncf_diff_from_fa_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 筹资活动产生的现金流量净额 | `ths_ncf_from_fa_stock` | DT_DOUBLE | D+C+UNIT |
| 汇率变动对现金及现金等价物的影响 | `ths_effect_of_exchange_chg_on_cce_stock` | DT_DOUBLE | D+C+UNIT |
| 直接法-现金及现金等价物净增加额差额(特殊报表科目) | `ths_cce_net_add_amt_diff_sri_dm_stock` | DT_DOUBLE | D+C+UNIT |
| 直接法-现金及现金等价物净增加额差额(合计平衡科目) | `ths_cce_net_add_amt_diff_tbi_dm_stock` | DT_DOUBLE | D+C+UNIT |
| 现金及现金等价物净增加额 | `ths_net_increase_in_cce_stock` | DT_DOUBLE | D+C+UNIT |
| 期初现金及现金等价物余额 | `ths_initial_cce_balance_stock` | DT_DOUBLE | D+C+UNIT |
| 期末现金及现金等价物余额 | `ths_final_balance_of_cce_stock` | DT_DOUBLE | D+C+UNIT |
| 现金流量表-净利润 | `ths_np_cfs_stock` | DT_DOUBLE | D+C+UNIT |
| 资产减值准备 | `ths_asset_impairment_reserve_stock` | DT_DOUBLE | D+C+UNIT |
| 信用减值损失 | `ths_credit_impairment_loss2_stock` | DT_DOUBLE | D+C+UNIT |
| 固定资产折旧、油气资产折耗、生产性生物资产折旧 | `ths_depreciation_etc_stock` | DT_DOUBLE | D+C+UNIT |
| 无形资产摊销 | `ths_intangible_assets_amortized_stock` | DT_DOUBLE | D+C+UNIT |
| 投资性房地产折旧 | `ths_depreciation_ire_stock` | DT_DOUBLE | D+C+UNIT |
| 使用权资产折旧 | `ths_rou_depreciation_stock` | DT_DOUBLE | D+C+UNIT |
| 长期待摊费用摊销 | `ths_lt_deferred_expenses_amrtzt_stock` | DT_DOUBLE | D+C+UNIT |
| 待摊费用减少 | `ths_deferred_expense_reduce_stock` | DT_DOUBLE | D+C+UNIT |
| 预提费用增加 | `ths_increase_in_accrued_expenses_stock` | DT_DOUBLE | D+C+UNIT |
| 处置固定资产、无形资产和其他长期资产的损失 | `ths_loss_of_disposal_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 固定资产报废损失 | `ths_fixed_assets_scrap_loss_stock` | DT_DOUBLE | D+C+UNIT |
| 公允价值变动损失 | `ths_loss_from_fv_chg_stock` | DT_DOUBLE | D+C+UNIT |
| 现金流量表-财务费用 | `ths_finance_cost_cfs_stock` | DT_DOUBLE | D+C+UNIT |
| 投资损失 | `ths_invest_loss_stock` | DT_DOUBLE | D+C+UNIT |
| 递延所得税资产减少 | `ths_dt_assets_decrease_stock` | DT_DOUBLE | D+C+UNIT |
| 递延所得税负债增加 | `ths_dt_liab_increase_stock` | DT_DOUBLE | D+C+UNIT |
| 存货的减少 | `ths_inventory_decrease_stock` | DT_DOUBLE | D+C+UNIT |
| 经营性应收项目的减少 | `ths_operating_items_decrease_stock` | DT_DOUBLE | D+C+UNIT |
| 经营性应付项目的增加 | `ths_increase_of_operating_item_stock` | DT_DOUBLE | D+C+UNIT |
| 其他 | `ths_si_other_stock` | DT_DOUBLE | D+C+UNIT |
| 间接法-经营活动现金流量净额差额(特殊报表科目) | `ths_ncf_diff_from_oa_im_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 间接法-经营活动现金流量净额差额(合计平衡科目) | `ths_ncf_diff_from_oa_im_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 间接法-经营活动产生的现金流量净额 | `ths_ncf_from_oa_im_stock` | DT_DOUBLE | D+C+UNIT |
| 债务转为资本 | `ths_debt_tranfer_to_capital_stock` | DT_DOUBLE | D+C+UNIT |
| 一年内到期的可转换公司债券 | `ths_cb_due_within1y_stock` | DT_DOUBLE | D+C+UNIT |
| 融资租入固定资产 | `ths_finance_lease_fixed_assets_stock` | DT_DOUBLE | D+C+UNIT |
| 现金的期末余额 | `ths_ending_balance_of_cash_stock` | DT_DOUBLE | D+C+UNIT |
| 现金的期初余额 | `ths_initial_balance_of_cash_stock` | DT_DOUBLE | D+C+UNIT |
| 现金等价物的期末余额 | `ths_si_final_balance_of_cce_stock` | DT_DOUBLE | D+C+UNIT |
| 现金等价物的期初余额 | `ths_initial_balance_of_cce_stock` | DT_DOUBLE | D+C+UNIT |
| 间接法-现金及现金等价物净增加额差额(特殊报表科目) | `ths_cce_net_add_diff_im_sri_stock` | DT_DOUBLE | D+C+UNIT |
| 间接法-现金及现金等价物净增加额差额(合计平衡科目) | `ths_cce_net_add_diff_im_tbi_stock` | DT_DOUBLE | D+C+UNIT |
| 间接法-现金及现金等价物净增加额 | `ths_net_increase_in_cce_im_stock` | DT_DOUBLE | D+C+UNIT |

## 根级指标

| 中文名 | API代码 | 数据类型 | 参数 |
|--------|--------|---------|------|
| 定期报告实际披露日期 | `ths_regular_report_actual_dd_stock` | DT_DATE | D |
| 定期报告预计披露日期 | `ths_periodic_report_fore_dd_stock` | DT_DATE | D |
| 定期报告预计披露日期(未披露) | `ths_upcom_periodic_report_fore_dd_stock` | DT_DATE | N |
| 定期报告最新报告期 | `ths_regular_report_latest_rp_stock` | DT_DATE | TD |
| 报表格式 | `ths_statement_format_stock` | DT_STRING | D |
