# ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating_activities

> 上游: [[raw/ricequant/cn_cs_fin/README|cn_cs_fin]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_fin/cf/ALL - cash_flow_from_operating_activities
- matrix 类型: raw_direct
- 数据变形描述: OTV dual index PIT: ann=info_date, biz=quarter-end, value=cash_flow_from_operating_activities
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v3 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_fin/cf/ALL/README|ALL]]
- raw 字段: secu_code, quarter, info_date, cash_flow_from_operating_activities
- 提取片段: raw[['secu_code','quarter','info_date','cash_flow_from_operating_activities']].dropna(subset=['info_date','quarter','cash_flow_from_operating_activities']) -> pivot(ann=info_date,biz=quarter.to_period('Q').end_time)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场财务 cf 表 PIT 全版本
- 时间范围: 2005-03-31 - 2026-03-31
- 复权方式: 不复权
- 频率: 1q
- 已知局限: 保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。; matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_fin_is_all_total_profitTTM|ricequant_cn_eq_stock_fin_is_all_total_profitTTM]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_total_profitTTM
- [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company|ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_financial_liabilities|ricequant_cn_eq_stock_fin_bs_all_financial_liabilities]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_financial_liabilities
- [[matrix/ricequant_cn_eq_stock_fin_is_all_profit_from_operation|ricequant_cn_eq_stock_fin_is_all_profit_from_operation]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_profit_from_operation
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_total_equity|ricequant_cn_eq_stock_fin_bs_all_total_equity]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_total_equity
- [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profitTTM|ricequant_cn_eq_stock_fin_is_all_net_profitTTM]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_net_profitTTM
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale|ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_advance_from_customers|ricequant_cn_eq_stock_fin_bs_all_advance_from_customers]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_advance_from_customers
- [[matrix/ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl|ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl
- [[matrix/ricequant_cn_eq_stock_fin_is_all_operating_revenueTTM|ricequant_cn_eq_stock_fin_is_all_operating_revenueTTM]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_operating_revenueTTM
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_short_term_loans|ricequant_cn_eq_stock_fin_bs_all_short_term_loans]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_short_term_loans
- [[matrix/ricequant_cn_eq_stock_fin_is_all_cost_of_goods_sold|ricequant_cn_eq_stock_fin_is_all_cost_of_goods_sold]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_cost_of_goods_sold
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_bill_receivable|ricequant_cn_eq_stock_fin_bs_all_bill_receivable]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_bill_receivable
- [[matrix/ricequant_cn_eq_stock_fin_is_all_financial_expenseTTM|ricequant_cn_eq_stock_fin_is_all_financial_expenseTTM]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_financial_expenseTTM
- [[matrix/ricequant_cn_eq_stock_fin_is_all_basic_earnings_per_share|ricequant_cn_eq_stock_fin_is_all_basic_earnings_per_share]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_basic_earnings_per_share
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year|ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_equity_parent_company|ricequant_cn_eq_stock_fin_bs_all_equity_parent_company]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_equity_parent_company
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_minority_interest|ricequant_cn_eq_stock_fin_bs_all_minority_interest]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_minority_interest
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_prepayment|ricequant_cn_eq_stock_fin_bs_all_prepayment]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_prepayment
- [[matrix/ricequant_cn_eq_stock_fin_is_ttm_operating_revenue|ricequant_cn_eq_stock_fin_is_ttm_operating_revenue]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_ttm_operating_revenue
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_long_term_payable|ricequant_cn_eq_stock_fin_bs_all_long_term_payable]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_long_term_payable
- [[matrix/ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit|ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit
- [[matrix/ricequant_cn_eq_stock_fin_is_all_operating_revenue|ricequant_cn_eq_stock_fin_is_all_operating_revenue]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_operating_revenue
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_contract_liabilities|ricequant_cn_eq_stock_fin_bs_all_contract_liabilities]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_contract_liabilities
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable|ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_borrowings_from_central_banks|ricequant_cn_eq_stock_fin_bs_all_borrowings_from_central_banks]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_borrowings_from_central_banks
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_cash_equivalent|ricequant_cn_eq_stock_fin_bs_all_cash_equivalent]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_cash_equivalent
- [[matrix/ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM|ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_bill_accts_receivable|ricequant_cn_eq_stock_fin_bs_all_bill_accts_receivable]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_bill_accts_receivable
- [[matrix/ricequant_cn_eq_stock_fin_is_all_financing_expense|ricequant_cn_eq_stock_fin_is_all_financing_expense]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_financing_expense
- [[matrix/ricequant_cn_eq_stock_fin_is_all_income_tax|ricequant_cn_eq_stock_fin_is_all_income_tax]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_income_tax
- [[matrix/ricequant_cn_eq_stock_fin_is_all_r_n_d|ricequant_cn_eq_stock_fin_is_all_r_n_d]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_r_n_d
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_inventory|ricequant_cn_eq_stock_fin_bs_all_inventory]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_inventory
- [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profit|ricequant_cn_eq_stock_fin_is_all_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_net_profit
- [[matrix/ricequant_cn_eq_stock_fin_cf_all_deferred_expense_amortization|ricequant_cn_eq_stock_fin_cf_all_deferred_expense_amortization]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_cf_all_deferred_expense_amortization
- [[matrix/ricequant_cn_eq_stock_fin_is_all_operating_profitTTM|ricequant_cn_eq_stock_fin_is_all_operating_profitTTM]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_operating_profitTTM
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_bond_payable|ricequant_cn_eq_stock_fin_bs_all_bond_payable]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_bond_payable
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_notes_payable|ricequant_cn_eq_stock_fin_bs_all_notes_payable]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_notes_payable
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_long_term_loans|ricequant_cn_eq_stock_fin_bs_all_long_term_loans]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_long_term_loans
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_accts_payable|ricequant_cn_eq_stock_fin_bs_all_accts_payable]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_accts_payable
- [[matrix/ricequant_cn_eq_stock_fin_cf_all_intangible_asset_amortization|ricequant_cn_eq_stock_fin_cf_all_intangible_asset_amortization]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_cf_all_intangible_asset_amortization
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_total_assets|ricequant_cn_eq_stock_fin_bs_all_total_assets]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_total_assets
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_short_term_debt|ricequant_cn_eq_stock_fin_bs_all_short_term_debt]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_short_term_debt
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_net_fixed_assets|ricequant_cn_eq_stock_fin_bs_all_net_fixed_assets]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_net_fixed_assets
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_total_liabilities|ricequant_cn_eq_stock_fin_bs_all_total_liabilities]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_total_liabilities
- [[matrix/ricequant_cn_eq_stock_fin_is_all_revenue|ricequant_cn_eq_stock_fin_is_all_revenue]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_revenue
- [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl|ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl
- [[matrix/ricequant_cn_eq_stock_fin_cf_all_fixed_asset_depreciation|ricequant_cn_eq_stock_fin_cf_all_fixed_asset_depreciation]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_cf_all_fixed_asset_depreciation
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_bill_accts_payable|ricequant_cn_eq_stock_fin_bs_all_bill_accts_payable]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_bill_accts_payable
- [[matrix/ricequant_cn_eq_stock_fin_bs_all_construction_in_progress|ricequant_cn_eq_stock_fin_bs_all_construction_in_progress]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_fin_bs_all_construction_in_progress
