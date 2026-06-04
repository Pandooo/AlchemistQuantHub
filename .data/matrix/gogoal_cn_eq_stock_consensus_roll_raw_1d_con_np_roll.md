# gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll

> 上游: [[raw/gogoal/consensus_roll/README|consensus_roll]]

## 1. 来源信息
- matrix 来源: gogoal.consensus_roll raw-state - con_np_roll
- 数据变形描述: OTV direct supplier roll field; no extra smoothing, blending, or forward-fill transform
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gogoal/consensus_roll/README|consensus_roll]]
- raw 字段: stock_code, con_date, con_np_roll
- 提取片段: raw[['stock_code','con_date','con_np_roll']].dropna(...) -> pivot(ann=biz=con_date)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 GoGoal 滚动一致预期
- 时间范围: 2006-01-04 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 字段本身是供应商 consensus_roll 结果；消费端若需再平滑或重构，必须在消费层实现。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_np_type|gogoal_cn_eq_stock_consensus_by_year_con_np_type]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_np_type
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_pb|gogoal_cn_eq_stock_consensus_by_year_con_pb]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_pb
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_or_yoy|gogoal_cn_eq_stock_consensus_by_year_con_or_yoy]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_or_yoy
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_pe|gogoal_cn_eq_stock_consensus_by_year_con_pe]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_pe
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_np_yoy|gogoal_cn_eq_stock_consensus_by_year_con_np_yoy]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_np_yoy
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_np|gogoal_cn_eq_stock_consensus_by_year_con_np]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_np
