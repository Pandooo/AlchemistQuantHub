# ricequant_cn_eq_industry_financial_monthly_n_count

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_fin/is/ALL + cn_cs_fin/bs/ALL + cn_cs_performance + cn_cs_forecast + gild CITIC industry
- 数据变形描述: TEAM p10 base industry financial metric: latest visible stock-level single-quarter metrics, forecast/performance/formal PIT events, industry MAD clipping, equal-weight industry mean.
- 初始化时间: 2026-06-03
- 更新时间: 2026-06-03
- 初始化用户: agent
- 当前版本: v1 (更新原因: TEAM industry rotation strict financial data repair)

## 2. raw 使用描述
- 来源 raw: .data/raw/ricequant/
- raw 字段: cn_cs_fin/is/ALL: operating_revenue, net_profit_parent_company, cn_cs_fin/bs/ALL: equity_parent_company, cn_cs_performance: roe_weighted, np_parent_minority_pany_yoy, operating_revenue_yoy, cn_cs_forecast: forecast_growth_rate_floor/ceiling, net_profit_yoy_const_forecast
- 提取片段: build_financial_base_matrices.py: derive single-quarter values from cumulative PIT statements; overlay performance/forecast events; monthly as-of snapshot; map stocks to CITIC industry; MAD mean.

## 3. 使用限制 + 数据局限
- 适用范围: 中信一级行业 CI005001-CI005030
- 时间范围: 2005-01-31 - 2026-05-29
- 复权方式: not applicable
- 频率: monthly month-end PIT snapshot
- 已知局限: This is a base metric matrix; final EMA smoothing, 4-week marginal change and cross-sectional ranking are intentionally not applied here.; RiceQuant forecast only provides net-profit forecast fields; it does not update ROE or revenue-yoy components.; RiceQuant ALL has multiple PIT versions but no Wind/Gild announcement-type tag.; Formal single-quarter derivation uses the latest stored prior-quarter/year-ago version for subtraction; the current report info_date is still used as the visibility date.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q|ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q
- [[matrix/ricequant_cn_eq_industry_financial_monthly_roe_single_q|ricequant_cn_eq_industry_financial_monthly_roe_single_q]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_industry_financial_monthly_roe_single_q
- [[matrix/ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q|ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q
