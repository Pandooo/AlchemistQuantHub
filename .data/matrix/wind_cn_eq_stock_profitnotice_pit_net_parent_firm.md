# wind_cn_eq_stock_profitnotice_pit_net_parent_firm

> 上游: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_profitnotice PIT - net_parent_firm
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=s_profitnotice_firstanndate, biz=s_profitnotice_period; raw field s_profitnotice_net_parent_firm × 10000 (万元→元)
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]
- raw 字段: wind_code, s_profitnotice_firstanndate, s_profitnotice_period, s_profitnotice_net_parent_firm
- 提取片段: s_profitnotice_net_parent_firm × 10000; pivot(ann=s_profitnotice_firstanndate,biz=s_profitnotice_period)

## 3. 使用限制 + 数据局限
- 适用范围: Wind A 股业绩预告 PIT
- 时间范围: 2000-06-30 - 2027-12-31
- 复权方式: not applicable
- 频率: event/report_period
- 已知局限: 万元→元换算; 预告稀疏事件数据; netprofitmin 在原始 md 中使用 NVL(min,max) 但本契约直取 s_profitnotice_net_parent_firm, 消费端如需 fallback 应自行处理。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_profitnotice_pit_netprofitmin|wind_cn_eq_stock_profitnotice_pit_netprofitmin]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_profitnotice_pit_netprofitmin
