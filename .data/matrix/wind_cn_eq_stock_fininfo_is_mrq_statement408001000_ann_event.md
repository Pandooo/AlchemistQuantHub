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
- 已知局限: 该 matrix 仅标识 Wind `statement_type=408001000` 记录存在性, 不是严格 PIT 财务版本表。Wind raw 对每个 `(wind_code, report_period)` 已压成快照, `ann_dt` 与 `actual_ann_dt` 可能分离, 因此该事件不能单独作为修正值可见日依据。正式财务因子仍应使用 [[raw/ricequant/cn_cs_fin/README|RQ cn_cs_fin]] PIT 全版本；本 matrix 只用于 Wind 旧版公式排查或 legacy 样本审计。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company|ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company]]: RQ PIT 全版本利润表字段, 正式财务因子优先源

### 4.2 同源其他可替代
- (待 agent 补充)
