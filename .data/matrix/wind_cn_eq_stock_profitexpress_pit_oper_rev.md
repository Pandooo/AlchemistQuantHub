# wind_cn_eq_stock_profitexpress_pit_oper_rev

> 上游: [[raw/wind/cn_eq_stock_profitexpress/README|cn_eq_stock_profitexpress]]

## 1. 来源信息
- matrix 来源: wind.AShareProfitExpress
- matrix 类型: factor (衍生式)
- 数据变形描述: PIT ann=actual_ann_dt (fallback ann_dt), biz=report_period, field=oper_rev
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitexpress/README|cn_eq_stock_profitexpress]]
- raw 字段: wind_code, actual_ann_dt, ann_dt, report_period, oper_rev
- 提取片段: ann=NVL(actual_ann_dt, ann_dt); pivot oper_rev

## 3. 使用限制 + 数据局限
- 适用范围: A 股业绩快报营业收入 (PIT)
- 时间范围: 2004-12-31 - 2026-03-31
- 单位: **元**
- 已知局限: 快报覆盖面 <30% 上市公司; 早期年份覆盖更少

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- Gild express: [[matrix/gild_cn_eq_stock_express_event_npparentcompanyowners|gild express NP]] / [[matrix/gild_cn_eq_stock_express_event_operatingrevenue|gild express OR]]
- RQ performance: [[raw/ricequant/cn_cs_performance/README|RQ cn_cs_performance]]
### 4.2 同源其他可替代
- (同表其他字段)
