# ricequant_cn_eq_stock_forecast_event_forecast_np_floor

> 上游: [[raw/ricequant/cn_cs_forecast/README|cn_cs_forecast]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_forecast - forecast_np_floor
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=info_date, biz=end_date; RQ 业绩预告直接字段
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v3 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_forecast/README|cn_cs_forecast]]
- raw 字段: secu_code, info_date, end_date, rice_create_tm, forecast_np_floor
- 提取片段: sort by secu_code,end_date,info_date,rice_create_tm; dedup keep last; pivot(ann=info_date,biz=end_date)

## 3. 使用限制 + 数据局限
- 适用范围: A 股业绩预告披露事件
- 时间范围: 2002-09-30 - 2027-12-31
- 复权方式: not adjusted
- 频率: event/PIT
- 已知局限: 业绩预告为披露事件，非全市场截面; 消费端按公式决定覆盖顺序。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_forecast_event_forecast_earning_floor|ricequant_cn_eq_stock_forecast_event_forecast_earning_floor]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_forecast_event_forecast_earning_floor
