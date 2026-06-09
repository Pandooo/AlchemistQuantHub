# gild_cn_eq_stock_forecast_object10_eprofitfloor

> 上游: [[raw/gild/cn_eq_stock_forecast/README|cn_eq_stock_forecast]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_forecast — forecastobject=10 eprofitfloor
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=infopubldate, biz=enddate, filter forecastobject=10 cumulative profit
- 初始化时间: 2026-06-06
- 更新时间: 2026-06-06
- 初始化用户: agent
- 当前版本: v1 (更新原因: enable legacy_whf_factors_daily NoticeNPMin factor smoke replication)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_forecast/README|cn_eq_stock_forecast]]
- raw 字段: secucode, exchange, infopubldate, enddate, forecastobject, eprofitfloor
- 提取片段: read all yearly partitions; keep forecastobject=10; convert secucode/exchange to ticker suffix; sort by symbol,enddate,infopubldate; pivot field=eprofitfloor

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场业绩预告 forecastobject=10
- 时间范围: 1998-12-31 - 2027-12-31
- 复权方式: 不复权
- 频率: event/PIT
- 已知局限: 业绩预告为事件披露，非全市场完整截面; 仅保留 forecastobject=10 累计利润，未混入季度利润、收入、EPS 或扣非对象; 不在 matrix 层与正式财报或业绩快报合并；消费端按复现公式决定报告期选择和缺失处理

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
