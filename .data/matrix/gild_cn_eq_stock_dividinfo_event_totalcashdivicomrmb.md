# gild_cn_eq_stock_dividinfo_event_totalcashdivicomrmb

> 上游: [[raw/gild/cn_eq_stock_dividinfo/README|cn_eq_stock_dividinfo]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_dividinfo event raw-state - totalcashdivicomrmb
- 数据变形描述: OTV PIT event: ann=latestinfopubldate, biz=enddate; direct dividend event field without annual/TTM aggregation
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_dividinfo/README|cn_eq_stock_dividinfo]]
- raw 字段: secucode, exchange, latestinfopubldate, enddate, totalcashdivicomrmb
- 提取片段: symbol=secucode+'.'+exchange; raw direct field -> pivot(ann=latestinfopubldate,biz=enddate)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场分红事件
- 时间范围: 1990-12-31 - 2026-06-30
- 复权方式: 不复权
- 频率: event
- 已知局限: 保留分红事件原始状态；年度、连续分红、TTM、3Y 聚合必须由消费端计算。; 同一 ann/biz/symbol 多事件由 OTV 形态按输入顺序保留最后一条；需要完整事件多键保留时应补事件型 handler。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_stock_dividinfo_event_eventprocedure|gild_cn_eq_stock_dividinfo_event_eventprocedure]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_dividinfo_event_eventprocedure
- [[matrix/gild_cn_eq_stock_dividinfo_event_exdividate_days|gild_cn_eq_stock_dividinfo_event_exdividate_days]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_dividinfo_event_exdividate_days
- [[matrix/gild_cn_eq_stock_dividinfo_event_ifdividend|gild_cn_eq_stock_dividinfo_event_ifdividend]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_dividinfo_event_ifdividend
