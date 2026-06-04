# ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm

> 上游: [[raw/ricequant/cn_cs_factor_valuation_1d/README|cn_cs_factor_valuation_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_factor_valuation_1d - dividend_yield_ttm
- 数据变形描述: OTV rebuild after ricequant raw schema refresh on 2026-05-26
- 初始化时间: 2026-05-26
- 更新时间: 2026-06-02
- 初始化用户: codex
- 当前版本: v8 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_factor_valuation_1d/README|cn_cs_factor_valuation_1d]]
- raw 字段: secu_code, date, dividend_yield_ttm
- 提取片段: raw[['secu_code', 'date', 'dividend_yield_ttm']].dropna(subset=['dividend_yield_ttm']) -> pivot ann=biz=date

## 3. 使用限制 + 数据局限
- 适用范围: A stock full market
- 时间范围: 2005-01-04 - 2026-06-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 2000-2004 only market_cap is available; other valuation factors start from 2005 where provided by RQData.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/matrix/ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm
- /Users/panyue/Projects/AlchemistQuantHub/.data/matrix/ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr
- /Users/panyue/Projects/AlchemistQuantHub/.data/matrix/ricequant_cn_eq_stock_valuation_1d_a_share_market_val.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_valuation_1d_a_share_market_val
- /Users/panyue/Projects/AlchemistQuantHub/.data/matrix/ricequant_cn_eq_stock_valuation_1d_market_cap.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_valuation_1d_market_cap
- /Users/panyue/Projects/AlchemistQuantHub/.data/matrix/ricequant_cn_eq_stock_valuation_1d_ps_ratio_ttm.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_valuation_1d_ps_ratio_ttm
