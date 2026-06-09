# ricequant_cn_eq_stock_performance_event_operating_revenue

> 上游: [[raw/ricequant/cn_cs_performance/README|cn_cs_performance]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_performance
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=info_date, biz=end_date, field=operating_revenue
- 初始化时间: 2026-06-08
- 更新时间: 2026-06-08
- 初始化用户: agent
- 当前版本: v2 (更新原因: v2: rebuilt from complete rolling-date PIT re-pull (25325 rows vs original 4020))

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_performance/README|cn_cs_performance]]
- raw 字段: secu_code, info_date, end_date, rice_create_tm, operating_revenue
- 提取片段: read all yearly partitions; sort by secu_code,end_date,info_date,rice_create_tm; pivot field=operating_revenue

## 3. 使用限制 + 数据局限
- 适用范围: A 股业绩快报披露股票
- 时间范围: 2003-12-31 - 2026-03-31
- 复权方式: not adjusted
- 频率: event/PIT
- 已知局限: 业绩快报为披露事件，非全市场完整截面; 不在 matrix 层与正式财报合并；消费端按复现公式决定覆盖顺序; 同一 ann_date/biz_date/symbol 多条记录按排序后的最后一条保留

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_performance_event_operating_profit|ricequant_cn_eq_stock_performance_event_operating_profit]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_performance_event_operating_profit
- [[matrix/ricequant_cn_eq_stock_performance_event_np_parent_owners|ricequant_cn_eq_stock_performance_event_np_parent_owners]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_performance_event_np_parent_owners
