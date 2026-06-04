# wind_cn_eq_stock_consensus_90d_fy1_dps_avg

> 上游: [[raw/wind/cn_eq_stock_consensus/README|cn_eq_stock_consensus]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_consensus raw-state 90D FY1 - s_est_avgdps
- 数据变形描述: OTV direct Wind consensus field filtered only by supplier dimensions consen_data_cycle_typ=263002000 and s_est_yeartype=FY1
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_consensus/README|cn_eq_stock_consensus]]
- raw 字段: wind_code, est_dt, consen_data_cycle_typ, s_est_yeartype, s_est_avgdps
- 提取片段: filter cycle=263002000 and yeartype=FY1; raw direct field -> pivot(ann=biz=est_dt)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 Wind 一致预期
- 时间范围: 2006-04-12 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 保留 Wind 90D/FY1 供应商维度；额外滚动、前填或跨源口径融合必须由消费端实现。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_consensus_90d_fy1_net_profit_avg|wind_cn_eq_stock_consensus_90d_fy1_net_profit_avg]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_consensus_90d_fy1_net_profit_avg
