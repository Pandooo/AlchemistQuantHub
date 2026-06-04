# gogoal_cn_eq_stock_report_forecast_by_year_forecast_np

> 上游: [[raw/gogoal/report/README|report]]

## 1. 来源信息
- matrix 来源: gogoal.report raw-state by report_year - forecast_np
- 数据变形描述: OTV PIT event: ann=create_date, biz=report_year-12-31; direct forecast field, no FY1 filtering or rolling median
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gogoal/report/README|report]]
- raw 字段: report_id, stock_code, create_date, report_year, forecast_np
- 提取片段: report_year_date=YYYY-12-31; raw forecast field -> pivot(ann=create_date,biz=report_year_date)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 GoGoal 研报预测明细
- 时间范围: 2005-12-31 - 2032-12-31
- 复权方式: 不复权
- 频率: event/by_year
- 已知局限: matrix 保留 report_year 业务期；FY1 选择和 180D rolling median 必须由消费端计算。; 同一 create_date/report_year/stock_code 多篇报告由 OTV 形态按输入顺序保留最后一条；完整报告事件保留需后续扩展三键事件 handler。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gogoal_cn_eq_stock_report_forecast_by_year_forecast_eps|gogoal_cn_eq_stock_report_forecast_by_year_forecast_eps]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_report_forecast_by_year_forecast_eps
- [[matrix/gogoal_cn_eq_stock_report_forecast_by_year_forecast_dps|gogoal_cn_eq_stock_report_forecast_by_year_forecast_dps]]: 同 (源/大类/子类/类型) 不同 indicator: gogoal_cn_eq_stock_report_forecast_by_year_forecast_dps
