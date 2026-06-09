# gild_cn_eq_stock_forecast_object10_eprofitfloor

> 上游: [[raw/gild/cn_eq_stock_forecast/README|cn_eq_stock_forecast]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_forecast object=10 - eprofitfloor
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=infopubldate, biz=enddate; filter forecastobject=10; derive symbol from secucode+exchange
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_forecast/README|cn_eq_stock_forecast]]
- raw 字段: secucode, exchange, infopubldate, enddate, forecastobject, eprofitfloor
- 提取片段: filter forecastobject=10; symbol=secucode+exchange; pivot(ann=infopubldate,biz=enddate)

## 3. 使用限制 + 数据局限
- 适用范围: A 股业绩预告 forecastobject=10 累计利润
- 时间范围: 2002-06-30 - 2027-12-31
- 复权方式: 不复权
- 频率: event/PIT
- 已知局限: 仅 forecastobject=10 (累计利润); 不含季度/收入/EPS 等其他对象; 消费端决定缺失处理。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
