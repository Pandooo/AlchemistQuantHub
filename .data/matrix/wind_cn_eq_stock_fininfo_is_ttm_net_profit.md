# wind_cn_eq_stock_fininfo_is_ttm_net_profit

> 上游: [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: wind.AShareIncomeStatement TTM - net_profit_excl_min_int_inc
- matrix 类型: source_normalized
- 数据变形描述: OTV source_normalized: Wind TTM field pivot with PIT report_period/ann_dt dual index
- 派生公式: source_normalized: Wind TTM net profit = upstream/vendor rolling latest-4-quarter net_profit_excl_min_int_inc; matrix deduplicates latest ann_dt per report_period and pivots ann=ann_dt,biz=report_period x wind_code.
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/TTM/README|TTM]]
- raw 字段: wind_code, ann_dt, report_period, net_profit_excl_min_int_inc
- 提取片段: raw[['wind_code','ann_dt','report_period','net_profit_excl_min_int_inc']].dropna(...) -> pivot(ann=ann_dt,biz=report_period)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1991-06-30 - 2026-03-31
- 复权方式: 不复权
- 频率: event
- 已知局限: TTM 口径来自 Wind 上游滚动 4 季/供应商字段，不是单季报表原值；消费端按 ann_date <= T 做 PIT 切片。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event|wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event
