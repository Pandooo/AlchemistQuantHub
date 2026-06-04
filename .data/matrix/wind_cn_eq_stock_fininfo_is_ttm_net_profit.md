# wind_cn_eq_stock_fininfo_is_ttm_net_profit

> 上游: [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: wind.AShareIncomeStatement TTM (Wind 数据库, 滚动12月口径)
- 数据变形描述: TTM = 最近4季净利润求和; 同(windcode,report_period)取 latest ann_dt; pivot (ann_dt, report_period) × wind_code → net_profit_excl_min_int_inc
- 初始化时间: 2026-05-23
- 更新时间: 2026-05-23
- 初始化用户: panyue
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: .data/raw/wind/cn_eq_stock_fininfo/is/TTM/
- raw 字段: wind_code, ann_dt, report_period, net_profit_excl_min_int_inc
- 提取片段: dedup(windcode,report_period,last ann_dt) → pivot

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1991-07-29 ~ 2026-04-13
- 单位: 元
- 频率: 季报披露周期
- 已知局限: TTM 由 Wind 预算 (最近4季求和), 非原始报表值; MultiIndex(ann_date, biz_date=report_period); 归母口径 (excl_min_int_inc)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm — ricequant 数据源

### 4.2 同源其他可替代
- wind_cn_eq_stock_fininfo_is_q_net_profit — 同源单季口径
