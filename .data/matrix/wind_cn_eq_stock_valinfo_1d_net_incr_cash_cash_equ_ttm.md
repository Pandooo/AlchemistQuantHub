# wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm

> 上游: [[raw/wind/cn_eq_stock_valinfo/README|cn_eq_stock_valinfo]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_valinfo — net_incr_cash_cash_equ_ttm
- matrix 类型: raw_direct
- 数据变形描述: OTV dual-index pivot trade_dt x wind_code -> net_incr_cash_cash_equ_ttm
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v1 (更新原因: TEAM strict Wind data repair)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_valinfo/README|cn_eq_stock_valinfo]]
- raw 字段: wind_code, trade_dt, net_incr_cash_cash_equ_ttm
- 提取片段: read all yearly partitions <= current year; pivot field=net_incr_cash_cash_equ_ttm

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-01 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: Wind 供应商估值衍生字段直落, 不做跨源融合或业务筛选; 行情估值类双 index 为 ann_date == biz_date == trade_dt; Wind 个股估值不是新研究默认主源, 主要用于严格复现和供应商口径对齐

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/gild_cn_eq_stock_valuation_1d_totalmv|gild_cn_eq_stock_valuation_1d_totalmv]]: Gild 总市值字段, 供应商口径不同
- [[matrix/ricequant_cn_eq_stock_valuation_1d_market_cap|ricequant_cn_eq_stock_valuation_1d_market_cap]]: RiceQuant 总市值字段, 平台默认 A 股估值源

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_price_div_dps|wind_cn_eq_stock_valinfo_1d_s_price_div_dps]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_price_div_dps
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_val_mv|wind_cn_eq_stock_valinfo_1d_s_val_mv]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_val_mv
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_val_pb_new|wind_cn_eq_stock_valinfo_1d_s_val_pb_new]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_val_pb_new
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_val_pe_ttm|wind_cn_eq_stock_valinfo_1d_s_val_pe_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_val_pe_ttm
- [[matrix/wind_cn_eq_stock_valinfo_1d_tot_shr_today|wind_cn_eq_stock_valinfo_1d_tot_shr_today]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_tot_shr_today
- [[matrix/wind_cn_eq_stock_valinfo_1d_net_profit_parent_comp_ttm|wind_cn_eq_stock_valinfo_1d_net_profit_parent_comp_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_net_profit_parent_comp_ttm
- [[matrix/wind_cn_eq_stock_valinfo_1d_oper_rev_ttm|wind_cn_eq_stock_valinfo_1d_oper_rev_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_oper_rev_ttm
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_dq_mv|wind_cn_eq_stock_valinfo_1d_s_dq_mv]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_dq_mv
