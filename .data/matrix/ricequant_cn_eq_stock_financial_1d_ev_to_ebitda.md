# ricequant_cn_eq_stock_financial_1d_ev_to_ebitda

> 上游: [[raw/ricequant/cn_cs_factor_financial_1d/README|cn_cs_factor_financial_1d]]

## 1. 来源信息
- matrix 来源: ricequant.get_factor(cn_cs_factor_financial_1d)
- matrix 类型: raw_direct
- 数据变形描述: RiceQuant daily financial factor field -> OTV matrix
- 初始化时间: 2026-06-06
- 更新时间: 2026-06-06
- 初始化用户: agent
- 当前版本: v1 (更新原因: fundamental_factor_recon RiceQuant source replacement)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_factor_financial_1d/README|cn_cs_factor_financial_1d]]
- raw 字段: secu_code, date, ev_to_ebitda
- 提取片段: data/pipeline/sources/ricequant/cn_cs_factor_financial_1d/build_financial_factor_matrices.py --fields ev_to_ebitda

## 3. 使用限制 + 数据局限
- 适用范围: A stock full market
- 时间范围: 2005-01-04 - 2026-06-05
- 复权方式: not adjusted
- 频率: 1d
- 已知局限: Daily precomputed financial factors; PIT semantics follow RiceQuant get_factor implementation; ann_date and biz_date both use RiceQuant factor date because this raw has no report announcement date column; Units and cleaning rules follow RiceQuant factor library source fields

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_financial_1d_adjusted_fully_diluted_earnings_per_share|ricequant_cn_eq_stock_financial_1d_adjusted_fully_diluted_earnings_per_share]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_adjusted_fully_diluted_earnings_per_share
- [[matrix/ricequant_cn_eq_stock_financial_1d_ebit|ricequant_cn_eq_stock_financial_1d_ebit]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_ebit
- [[matrix/ricequant_cn_eq_stock_financial_1d_return_on_invested_capital|ricequant_cn_eq_stock_financial_1d_return_on_invested_capital]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_return_on_invested_capital
- [[matrix/ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0|ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0
- [[matrix/ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_ttm|ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_ttm
- [[matrix/ricequant_cn_eq_stock_financial_1d_ebitda|ricequant_cn_eq_stock_financial_1d_ebitda]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_ebitda
- [[matrix/ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_lyr|ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_lyr]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_lyr
- [[matrix/ricequant_cn_eq_stock_financial_1d_adjusted_earnings_per_share|ricequant_cn_eq_stock_financial_1d_adjusted_earnings_per_share]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_adjusted_earnings_per_share
- [[matrix/ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0|ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0
