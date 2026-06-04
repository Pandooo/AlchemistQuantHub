# ricequant_cn_eq_index_indicator_1d_free_circulation_market_value

> 上游: [[raw/ricequant/cn_indx_indicator/README|cn_indx_indicator]]

## 1. 来源信息
- matrix 来源: ricequant.cn_indx_indicator - RQData index_indicator() field=free_circulation_market_value
- 数据变形描述: OTV: pivot RiceQuant index daily indicator field into date x index matrix; full local raw history, all locally cached indexes.
- 初始化时间: 2026-05-31
- 更新时间: 2026-05-31
- 初始化用户: codex
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_indx_indicator/README|cn_indx_indicator]]
- raw 字段: secu_code, date, free_circulation_market_value
- 提取片段: select secu_code,date,free_circulation_market_value; pivot(index=date, columns=secu_code, values=free_circulation_market_value)

## 3. 使用限制 + 数据局限
- 适用范围: China equity/index market: all indexes present in local RiceQuant cn_indx_indicator raw cache
- 时间范围: 2005-01-04 - 2026-05-06
- 复权方式: not applicable
- 频率: 1d
- 已知局限: Fields are RiceQuant index_indicator() output; exact PE/PB aggregation methodology follows RQData.; No explicit announcement timestamp; ann_date == biz_date == date.; Do not default to any legacy index valuation source; run source review for unavailable index valuation fields.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_index_indicator_1d_pb_ttm|ricequant_cn_eq_index_indicator_1d_pb_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_index_indicator_1d_pb_ttm
- [[matrix/ricequant_cn_eq_index_indicator_1d_circulation_market_value|ricequant_cn_eq_index_indicator_1d_circulation_market_value]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_index_indicator_1d_circulation_market_value
- [[matrix/ricequant_cn_eq_index_indicator_1d_pb_lyr|ricequant_cn_eq_index_indicator_1d_pb_lyr]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_index_indicator_1d_pb_lyr
- [[matrix/ricequant_cn_eq_index_indicator_1d_total_market_value|ricequant_cn_eq_index_indicator_1d_total_market_value]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_index_indicator_1d_total_market_value
- [[matrix/ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm|ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm
- [[matrix/ricequant_cn_eq_index_indicator_1d_pe_lyr|ricequant_cn_eq_index_indicator_1d_pe_lyr]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_index_indicator_1d_pe_lyr
- [[matrix/ricequant_cn_eq_index_indicator_1d_pe_ttm|ricequant_cn_eq_index_indicator_1d_pe_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_index_indicator_1d_pe_ttm
- [[matrix/ricequant_cn_eq_index_indicator_1d_pb_lf|ricequant_cn_eq_index_indicator_1d_pb_lf]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_index_indicator_1d_pb_lf
