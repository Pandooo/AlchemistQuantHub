# wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm

> 上游: [[raw/wind/cn_eq_stock_valinfo/README|cn_eq_stock_valinfo]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_valinfo - net_incr_cash_cash_equ_ttm
- matrix 类型: raw_direct
- 数据变形描述: OTV direct Wind stock valuation field (ann=biz=trade_dt)
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_valinfo/README|cn_eq_stock_valinfo]]
- raw 字段: trade_dt, wind_code, net_incr_cash_cash_equ_ttm
- 提取片段: raw[['trade_dt','wind_code','net_incr_cash_cash_equ_ttm']].dropna(...) -> pivot(ann=biz=trade_dt)

## 3. 使用限制 + 数据局限
- 适用范围: Wind A 股估值日频字段
- 时间范围: 1998-09-28 - 2026-06-04
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)
