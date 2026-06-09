# gogoal_cn_eq_stock_consensus_by_year_con_npgrate_26w

> 上游: [[raw/gogoal/consensus/README|consensus]]

## 1. 来源信息
- matrix 来源: gogoal.consensus raw-state by con_year - con_npgrate_26w
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1 (更新原因: enable legacy_whf_factors_daily consensus factor replication)

## 2. raw 使用描述
- 来源 raw: [[raw/gogoal/consensus/README|consensus]]
- raw 字段: stock_code, con_date, con_year, con_npgrate_26w
- 提取片段: read all yearly partitions; sort by stock_code,con_year,con_date; pivot field=con_npgrate_26w, ann_date=con_date, biz_date=con_year-12-31

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 GoGoal 一致预期
- 时间范围: 2004-12-31 - 2028-12-31
- 复权方式: 不复权
- 频率: 1d/by_year
- 已知局限: matrix 保留 con_year 业务期；FY0/FY1/FY2 选择由消费端按旧公式处理; 同一 ann_date/biz_date/symbol 多条记录按 raw 排序后的最后一条保留; 不在 matrix 层做财报实际值或 Wind/RQ 一致预期替代

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_or_type|gogoal_cn_eq_stock_consensus_by_year_con_or_type]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_or_type
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_np_type|gogoal_cn_eq_stock_consensus_by_year_con_np_type]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_np_type
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_pb|gogoal_cn_eq_stock_consensus_by_year_con_pb]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_pb
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_eps_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_eps_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_eps_roll
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_or_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_or_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_or_roll
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_roe|gogoal_cn_eq_stock_consensus_by_year_con_roe]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_roe
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_npcgrate_2y|gogoal_cn_eq_stock_consensus_by_year_con_npcgrate_2y]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_npcgrate_2y
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_or_yoy|gogoal_cn_eq_stock_consensus_by_year_con_or_yoy]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_or_yoy
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_npgrate_4w|gogoal_cn_eq_stock_consensus_by_year_con_npgrate_4w]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_npgrate_4w
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_or_yoy_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_or_yoy_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_or_yoy_roll
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_roe_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_roe_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_roe_roll
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_ps_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_ps_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_ps_roll
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_na|gogoal_cn_eq_stock_consensus_by_year_con_na]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_na
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_npgrate_52w|gogoal_cn_eq_stock_consensus_by_year_con_npgrate_52w]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_npgrate_52w
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_eps_type|gogoal_cn_eq_stock_consensus_by_year_con_eps_type]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_eps_type
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_pe|gogoal_cn_eq_stock_consensus_by_year_con_pe]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_pe
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_peg_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_peg_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_peg_roll
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_na_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_na_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_na_roll
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_npgrate_1w|gogoal_cn_eq_stock_consensus_by_year_con_npgrate_1w]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_npgrate_1w
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_np_yoy|gogoal_cn_eq_stock_consensus_by_year_con_np_yoy]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_np_yoy
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_np|gogoal_cn_eq_stock_consensus_by_year_con_np]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_np
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_eps|gogoal_cn_eq_stock_consensus_by_year_con_eps]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_eps
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_pb_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_pb_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_pb_roll
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_npcgrate_2y_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_npcgrate_2y_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_npcgrate_2y_roll
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_pe_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_pe_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_pe_roll
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_ps|gogoal_cn_eq_stock_consensus_by_year_con_ps]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_ps
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_npgrate_13w|gogoal_cn_eq_stock_consensus_by_year_con_npgrate_13w]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_npgrate_13w
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_peg|gogoal_cn_eq_stock_consensus_by_year_con_peg]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_peg
- [[matrix/gogoal_cn_eq_stock_consensus_by_year_con_or|gogoal_cn_eq_stock_consensus_by_year_con_or]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_by_year_con_or
- [[matrix/gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_yoy_roll|gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_yoy_roll]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_yoy_roll
