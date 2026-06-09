# ricequant_cn_eq_stock_financial_1d_adjusted_fully_diluted_earnings_per_share

> 上游: [[raw/ricequant/cn_cs_factor_financial_1d/README|cn_cs_factor_financial_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_factor_financial_1d - adjusted_fully_diluted_earnings_per_share
- matrix 类型: raw_direct
- 数据变形描述: OTV direct daily supplier financial factor (ann=biz=date)
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v3 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_factor_financial_1d/README|cn_cs_factor_financial_1d]]
- raw 字段: date, secu_code, adjusted_fully_diluted_earnings_per_share
- 提取片段: raw[['date','secu_code','adjusted_fully_diluted_earnings_per_share']].dropna(...) -> pivot(ann=biz=date)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 RQData 预计算财务日频因子
- 时间范围: 2007-02-08 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 供应商预计算日频字段；若旧版公式需要季度 PIT 财报，优先使用 cn_cs_fin/*/ALL raw-state matrix。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_financial_1d_ebit|ricequant_cn_eq_stock_financial_1d_ebit]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_ebit
- [[matrix/ricequant_cn_eq_stock_financial_1d_return_on_invested_capital|ricequant_cn_eq_stock_financial_1d_return_on_invested_capital]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_return_on_invested_capital
- [[matrix/ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0|ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0
- [[matrix/ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_ttm|ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_ttm
- [[matrix/ricequant_cn_eq_stock_financial_1d_ebitda|ricequant_cn_eq_stock_financial_1d_ebitda]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_ebitda
- [[matrix/ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_lyr|ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_lyr]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_lyr
- [[matrix/ricequant_cn_eq_stock_financial_1d_adjusted_earnings_per_share|ricequant_cn_eq_stock_financial_1d_adjusted_earnings_per_share]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_adjusted_earnings_per_share
- [[matrix/ricequant_cn_eq_stock_financial_1d_ev_to_ebitda|ricequant_cn_eq_stock_financial_1d_ev_to_ebitda]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_ev_to_ebitda
- [[matrix/ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0|ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0
