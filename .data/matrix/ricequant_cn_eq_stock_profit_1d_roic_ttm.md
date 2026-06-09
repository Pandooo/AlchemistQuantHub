# ricequant_cn_eq_stock_profit_1d_roic_ttm

> 上游: [[matrix/ricequant_cn_eq_stock_fin_is_all_profit_from_operation|ricequant_cn_eq_stock_fin_is_all_profit_from_operation]] · [[matrix/ricequant_cn_eq_stock_fin_is_all_income_tax|ricequant_cn_eq_stock_fin_is_all_income_tax]] · [[matrix/ricequant_cn_eq_stock_fin_is_all_financing_expense|ricequant_cn_eq_stock_fin_is_all_financing_expense]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_total_assets|ricequant_cn_eq_stock_fin_bs_all_total_assets]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_total_liabilities|ricequant_cn_eq_stock_fin_bs_all_total_liabilities]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_short_term_loans|ricequant_cn_eq_stock_fin_bs_all_short_term_loans]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_financial_liabilities|ricequant_cn_eq_stock_fin_bs_all_financial_liabilities]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year|ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_short_term_debt|ricequant_cn_eq_stock_fin_bs_all_short_term_debt]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_long_term_loans|ricequant_cn_eq_stock_fin_bs_all_long_term_loans]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_bond_payable|ricequant_cn_eq_stock_fin_bs_all_bond_payable]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_long_term_payable|ricequant_cn_eq_stock_fin_bs_all_long_term_payable]] · [[matrix/ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale|ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale]]

## 1. 来源信息
- matrix 来源: ricequant financial statements
- matrix 类型: factor (因子衍生 matrix，由 factor owner 维护，非 raw 直转)
- owner_code: legacy_single_factors_daily
- 数据变形描述: ROIC_TTM = TTM NOPAT(OP-TAX+FIN_EXP) / 4季滚动均值投入资本(TA-TL+DEBT).
- 派生公式: ROIC_TTM = TTM(OP - TAX + FIN_EXP) / rolling_4q_mean(TA - TL + DEBT)
- rebuild_hint: `.venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/exploration/build_temp_matrices.py --factors TTM`
- 初始化时间: 
- 更新时间: 
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. 上游 matrix 描述
- 上游 matrix: ricequant_cn_eq_stock_fin_is_all_profit_from_operation, ricequant_cn_eq_stock_fin_is_all_income_tax, ricequant_cn_eq_stock_fin_is_all_financing_expense, ricequant_cn_eq_stock_fin_bs_all_total_assets, ricequant_cn_eq_stock_fin_bs_all_total_liabilities, ricequant_cn_eq_stock_fin_bs_all_short_term_loans, ricequant_cn_eq_stock_fin_bs_all_financial_liabilities, ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year, ricequant_cn_eq_stock_fin_bs_all_short_term_debt, ricequant_cn_eq_stock_fin_bs_all_long_term_loans, ricequant_cn_eq_stock_fin_bs_all_bond_payable, ricequant_cn_eq_stock_fin_bs_all_long_term_payable, ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale
- 构建脚本: build_temp_matrices.py::build_ttm()

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2005-12-31 - 2026-03-31
- 复权方式: 不复权
- 频率: event
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_profit_1d_roic_q|ricequant_cn_eq_stock_profit_1d_roic_q]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_profit_1d_roic_q
- [[matrix/ricequant_cn_eq_stock_profit_1d_roa_q|ricequant_cn_eq_stock_profit_1d_roa_q]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_profit_1d_roa_q
- [[matrix/ricequant_cn_eq_stock_profit_1d_roa_ttm|ricequant_cn_eq_stock_profit_1d_roa_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_profit_1d_roa_ttm
- [[matrix/ricequant_cn_eq_stock_profit_1d_roe_q|ricequant_cn_eq_stock_profit_1d_roe_q]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_profit_1d_roe_q
- [[matrix/ricequant_cn_eq_stock_profit_1d_roe_ttm|ricequant_cn_eq_stock_profit_1d_roe_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_profit_1d_roe_ttm
