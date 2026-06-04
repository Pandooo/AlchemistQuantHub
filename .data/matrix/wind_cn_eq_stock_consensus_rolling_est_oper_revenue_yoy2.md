# wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy2

> 上游: [[raw/wind/cn_eq_stock_consensus_rolling/README|cn_eq_stock_consensus_rolling]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_consensus_rolling — est_oper_revenue rolling_type=YOY2
- 数据变形描述: OTV dual-index pivot est_dt x wind_code -> field; filter rolling_type=YOY2 in matrix build
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: legacy_single_factors_daily Wind rolling consensus forecast inputs)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_consensus_rolling/README|cn_eq_stock_consensus_rolling]]
- raw 字段: wind_code, est_dt, rolling_type, est_oper_revenue
- 提取片段: read all yearly partitions <= current year; filter rolling_type=YOY2; pivot field=est_oper_revenue

## 3. 使用限制 + 数据局限
- 适用范围: Wind A 股滚动一致预测全市场
- 时间范围: 2004-11-24 - 2025-01-24
- 复权方式: 不复权
- 频率: sparse_daily_observation
- 已知局限: raw 层保留 AShareConsensusRollingData 全表; 本 matrix 仅拆出 legacy 因子需要的 rolling_type/field 输入; 旧脚本 FY1 Wind forecast SQL 使用 YOY 选每月最新日期后 JOIN YOY2 值; factor.py 消费层负责复刻该旧口径; 该 matrix 为稀疏观察值, 因子依赖应使用 sparse_ffill 或在消费侧处理可见日

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_consensus_90d_fy1_dps_avg|wind_cn_eq_stock_consensus_90d_fy1_dps_avg]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_consensus_90d_fy1_dps_avg
- [[matrix/wind_cn_eq_stock_consensus_90d_fy1_net_profit_avg|wind_cn_eq_stock_consensus_90d_fy1_net_profit_avg]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_consensus_90d_fy1_net_profit_avg
- [[matrix/wind_cn_eq_stock_consensus_rolling_net_profit_yoy|wind_cn_eq_stock_consensus_rolling_net_profit_yoy]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_consensus_rolling_net_profit_yoy
- [[matrix/wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy|wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy
- [[matrix/wind_cn_eq_stock_consensus_rolling_net_profit_yoy2|wind_cn_eq_stock_consensus_rolling_net_profit_yoy2]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_consensus_rolling_net_profit_yoy2
