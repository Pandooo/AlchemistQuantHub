# wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy2

> 上游: [[raw/wind/cn_eq_stock_consensus_rolling/README|cn_eq_stock_consensus_rolling]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_consensus_rolling - est_oper_revenue/YOY2
- matrix 类型: raw_direct
- 数据变形描述: OTV direct Wind rolling consensus field filtered by rolling_type=YOY2 (ann=biz=est_dt)
- 初始化时间: 2026-06-08
- 更新时间: 2026-06-08
- 初始化用户: agent
- 当前版本: v4 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_consensus_rolling/README|cn_eq_stock_consensus_rolling]]
- raw 字段: wind_code, est_dt, rolling_type, est_oper_revenue
- 提取片段: filter rolling_type=YOY2; raw[['wind_code','est_dt','est_oper_revenue']] -> pivot(ann=biz=est_dt)

## 3. 使用限制 + 数据局限
- 适用范围: Wind A 股 rolling consensus legacy fields
- 时间范围: 2004-11-24 - 2025-01-24
- 复权方式: 不复权
- 频率: 1d
- 已知局限: raw 表保留全 rolling_type；本 matrix 只按旧基础因子需要筛选 YOY/YOY2。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_consensus_rolling_net_profit_yoy|wind_cn_eq_stock_consensus_rolling_net_profit_yoy]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_consensus_rolling_net_profit_yoy
- [[matrix/wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy|wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy
- [[matrix/wind_cn_eq_stock_consensus_rolling_net_profit_yoy2|wind_cn_eq_stock_consensus_rolling_net_profit_yoy2]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_consensus_rolling_net_profit_yoy2
