# wind_cn_eq_stock_finexpress_oa_pit_oper_rev

> 上游: [[matrix/wind_cn_eq_stock_profitexpress_pit_oper_rev|express OR]] · [[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev|formal OR OA]]

## 1. 来源信息
- matrix 来源: express + formal_OA 二源合并
- matrix 类型: **factor** (多源合并)
- source_type: factor
- 数据变形描述: WHF get_express_data('OPER_REV') + get_data() OA 合并的 matrix 层复现
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 matrix:
  - [[matrix/wind_cn_eq_stock_profitexpress_pit_oper_rev|express OR]] (priority=0)
  - [[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev|formal OR OA]] (priority=2)

## 3. 使用限制 + 数据局限
- 适用范围: WHF ExpressOR OA 口径
- 时间范围: 1990-06-30 - 2026-03-31
- 单位: **元**

## 4. 数据替代方向
### 4.1 同类型
- [[matrix/ricequant_cn_eq_stock_fin_is_all_operating_revenue|RQ formal OR]] + [[matrix/ricequant_cn_eq_stock_performance_event_operating_revenue|RQ express OR]]
### 4.2 非 OA
- [[matrix/wind_cn_eq_stock_finexpress_pit_oper_rev|Original-only 版本]]
