# gogoal_cn_eq_stock_forecast_adjust_num_down_num_q

> 上游: [[raw/gogoal/stat_forecast_adjust_num/README|stat_forecast_adjust_num]]

## 1. 来源信息
- matrix 来源: gogoal.stat_forecast_adjust_num by con_year - down_num_q
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=con_date, biz=con_year-12-31; direct forecast adjust count field=down_num_q
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1 (更新原因: legacy WHF PEPS adjustment factor candidate smoke validation)

## 2. raw 使用描述
- 来源 raw: [[raw/gogoal/stat_forecast_adjust_num/README|stat_forecast_adjust_num]]
- raw 字段: stock_code, con_date, con_year, down_num_q
- 提取片段: read all yearly partitions; sort by stock_code,con_year,con_date; pivot field=down_num_q, ann_date=con_date, biz_date=con_year-12-31

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 GoGoal forecast adjust count
- 时间范围: 2009-12-31 - 2026-12-31
- 复权方式: 不复权
- 频率: 1d/by_year
- 已知局限: matrix 保留 con_year 业务期；具体 FY 选择由消费端按复现公式处理。; 该表为 GoGoal 派生统计报告数，不等同于 rpt_earnings_adjust 明细。; 不在 matrix 层做报告期过滤、机构去重或因子聚合。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gogoal_cn_eq_stock_forecast_adjust_num_up_num_q|gogoal_cn_eq_stock_forecast_adjust_num_up_num_q]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_forecast_adjust_num_up_num_q
