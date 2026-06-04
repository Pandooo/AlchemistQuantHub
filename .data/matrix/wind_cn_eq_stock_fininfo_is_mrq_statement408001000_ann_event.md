# wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event

> 上游: [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_fininfo/is/MRQ statement_type=408001000
- matrix 类型: raw_direct
- 数据变形描述: OTV event flag: ann=ann_dt, biz=report_period, value=1 for statement_type=408001000
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/MRQ/README|MRQ]]
- raw 字段: wind_code, ann_dt, report_period, statement_type
- 提取片段: filter statement_type=408001000; add event=1; pivot(ann=ann_dt,biz=report_period)

## 3. 使用限制 + 数据局限
- 适用范围: Wind A 股利润表 MRQ 公告事件
- 时间范围: 1990-06-30 - 2026-03-31
- 复权方式: not applicable
- 频率: event/report_period
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
