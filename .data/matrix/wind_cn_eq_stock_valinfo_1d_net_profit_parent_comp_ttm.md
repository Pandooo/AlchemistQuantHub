# wind_cn_eq_stock_valinfo_1d_net_profit_parent_comp_ttm

> 上游: [[raw/wind/cn_eq_stock_valinfo/README|cn_eq_stock_valinfo]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_valinfo - net_profit_parent_comp_ttm
- matrix 类型: raw_direct
- 数据变形描述: OTV direct Wind stock valuation field (ann=biz=trade_dt)
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_valinfo/README|cn_eq_stock_valinfo]]
- raw 字段: trade_dt, wind_code, net_profit_parent_comp_ttm
- 提取片段: raw[['trade_dt','wind_code','net_profit_parent_comp_ttm']].dropna(...) -> pivot(ann=biz=trade_dt)

## 3. 使用限制 + 数据局限
- 适用范围: Wind A 股估值日频字段
- 时间范围: 1990-12-01 - 2026-06-09
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_price_div_dps|wind_cn_eq_stock_valinfo_1d_s_price_div_dps]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_price_div_dps
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_val_mv|wind_cn_eq_stock_valinfo_1d_s_val_mv]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_val_mv
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_val_pb_new|wind_cn_eq_stock_valinfo_1d_s_val_pb_new]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_val_pb_new
- [[matrix/wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm|wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_val_pe_ttm|wind_cn_eq_stock_valinfo_1d_s_val_pe_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_val_pe_ttm
- [[matrix/wind_cn_eq_stock_valinfo_1d_tot_shr_today|wind_cn_eq_stock_valinfo_1d_tot_shr_today]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_tot_shr_today
- [[matrix/wind_cn_eq_stock_valinfo_1d_oper_rev_ttm|wind_cn_eq_stock_valinfo_1d_oper_rev_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_oper_rev_ttm
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_dq_mv|wind_cn_eq_stock_valinfo_1d_s_dq_mv]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_valinfo_1d_s_dq_mv
