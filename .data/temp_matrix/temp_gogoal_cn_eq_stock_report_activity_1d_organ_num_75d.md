---
temp_matrix:
  owner_code: legacy_whf_factors_daily
  rebuild_hint: .venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_report_activity/build_report_activity_temp_matrices.py
  upstream_matrices:
  - ricequant_cn_eq_stock_quote_1d_close
  stale: false
  research_project: factor/research/panyue/legacy_whf_factors_daily
---
# temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_75d

> 上游: [[raw/gogoal/report_event/README|report_event]]

## 1. 来源信息
- matrix 来源: GoGoal report_event WHF legacy report activity - organ_num_75d
- matrix 类型: temp_matrix
- 数据变形描述: WHF legacy unique institution count over the latest 75 SHSZ sessions: filter report_event.create_date in [start,T], drop_duplicates(organ_id,stock_code), count by stock, restrict to RQ-close active symbols.
- 派生公式: count_unique(organ_id, stock_code, create_date in last 75 sessions)
- 初始化时间: 2026-06-06
- 更新时间: 2026-06-06
- 初始化用户: agent
- 当前版本: v1 (更新原因: enable legacy_whf_factors_daily report activity factor replication)

## 2. raw 使用描述
- 来源 raw: [[raw/gogoal/report_event/README|report_event]]
- raw 字段: report_id, stock_code, organ_id, create_date
- 提取片段: read all report_event yearly partitions; normalize stock_code to Wind; sliding unique-count window=75, kind=organ_num; active universe from ricequant_cn_eq_stock_quote_1d_close.notna()

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 GoGoal 研报事件活动度
- 时间范围: 2006-01-04 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: RQ close 非空列近似旧 zipline ALLSHARE mask；原始 RptForecastSTK 每日快照不可直接消费。; 该矩阵是 owner 可重建 temp matrix，不进入基础 matrix catalog。; create_date 落在自然日周末的报告会在下一交易日窗口内按 create_date<=T 进入。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_60d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_60d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_20d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_20d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_10d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_10d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_25d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_25d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_75d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_75d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_20d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_20d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_60d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_60d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_25d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_25d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_10d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_10d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise
