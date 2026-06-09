# wind_cn_eq_stock_fininfo_is_pit_net_profit

> 上游: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS]]

## 1. 来源信息
- matrix 来源: wind.AShareIncome (MRQ)
- matrix 类型: factor (衍生式, statement_type 过滤)
- 数据变形描述: PIT: statement_type=408001000 (原始合并报表, 首次公告); ann=actual_ann_dt, biz=report_period, field=net_profit_excl_min_int_inc
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS MRQ]]
- raw 字段: wind_code, actual_ann_dt, report_period, statement_type, net_profit_excl_min_int_inc
- 提取片段: WHERE statement_type='408001000'; pivot net_profit_excl_min_int_inc

## 3. 使用限制 + 数据局限
- 适用范围: A 股正式财报归母净利润 (PIT, 仅原始口径)
- 时间范围: 1990-06-30 - 2026-03-31
- 单位: **元**
- statement_type: **408001000** (原始合并报表, PIT 安全)
  - 不含 408004000 (调整后, 非 PIT)
  - 不含 408005000 (更正前)
- 已知局限: Wind 可能合并修正报告到历史, 导致 408001000 也可能含后验修正; 严格 PIT 应使用 RQ PIT 全版本

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[raw/ricequant/cn_cs_fin/README|RQ cn_cs_fin ALL]]: RQ 正式财报 PIT 全版本 (优先源)
### 4.2 同源其他可替代
- 其他 statement_type 口径 (408004000 调整后, 408050000 调整前)
