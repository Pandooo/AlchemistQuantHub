# gild_cn_eq_stock_express_event_operatingprofit

> 上游: [[raw/gild/cn_eq_stock_express/README|cn_eq_stock_express]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_express — operatingprofit
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=infopubldate, biz=enddate, direct express disclosure field
- 初始化时间: 2026-06-06
- 更新时间: 2026-06-06
- 初始化用户: agent
- 当前版本: v1 (更新原因: enable legacy_whf_factors_daily FAST factor smoke replication)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_express/README|cn_eq_stock_express]]
- raw 字段: secucode, secumarket, infopubldate, enddate, ifnew, jsid, operatingprofit
- 提取片段: read all yearly partitions; convert secucode/secumarket to ticker suffix; sort by symbol,enddate,infopubldate,ifnew,jsid; pivot field=operatingprofit

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场业绩快报披露股票
- 时间范围: 2003-12-31 - 2026-03-31
- 复权方式: 不复权
- 频率: event/PIT
- 已知局限: 业绩快报为自愿披露事件，非全市场完整截面; 不在 matrix 层与正式财报合并；消费端按复现公式决定报告期选择和缺失处理; 同一 ann_date/biz_date/symbol 多条记录按排序后的最后一条保留

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_stock_express_event_operatingrevenue|gild_cn_eq_stock_express_event_operatingrevenue]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_express_event_operatingrevenue
- [[matrix/gild_cn_eq_stock_express_event_npparentcompanyowners|gild_cn_eq_stock_express_event_npparentcompanyowners]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_express_event_npparentcompanyowners
