# ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm

> 上游: [[raw/ricequant/cn_cs_factor_valuation_1d/README|cn_cs_factor_valuation_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_factor_valuation_1d - dividend_yield_ttm
- matrix 类型: raw_direct
- 数据变形描述: OTV direct valuation factor pivot (ann==biz=date)
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v2 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_factor_valuation_1d/README|cn_cs_factor_valuation_1d]]
- raw 字段: secu_code, date, dividend_yield_ttm
- 提取片段: raw[['secu_code','date','dividend_yield_ttm']].dropna(subset=['dividend_yield_ttm']) -> pivot(ann=biz=date)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2005-01-04 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 2000-2004 仅 market_cap 有历史值；其他估值字段从 2005 起按 RQData 提供。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm|ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm
- [[matrix/ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr|ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr
- [[matrix/ricequant_cn_eq_stock_valuation_1d_market_cap|ricequant_cn_eq_stock_valuation_1d_market_cap]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_valuation_1d_market_cap
