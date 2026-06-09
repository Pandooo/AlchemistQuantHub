# wind_cn_eq_stock_profitnotice_pit_netprofitmin

> 上游: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]

## 1. 来源信息
- matrix 来源: wind.AShareProfitNotice
- matrix 类型: factor (衍生式, 多字段合并)
- 数据变形描述: NVL(s_profitnotice_netprofitmin, s_profitnotice_netprofitmax) × 10000 (万元→元); PIT ann=s_profitnotice_firstanndate, biz=s_profitnotice_period; 过滤 ann-biz >= -90d
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1 (更新原因: 从 Wind raw 重建, 替代旧 event_netprofitmin)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]
- raw 字段: wind_code, s_profitnotice_firstanndate, s_profitnotice_period, s_profitnotice_netprofitmin, s_profitnotice_netprofitmax
- 提取片段: NVL(netprofitmin, netprofitmax) × 10000; ann-biz >= -90d

## 3. 使用限制 + 数据局限
- 适用范围: A 股业绩预告净利下限 (PIT)
- 时间范围: 2002-06-30 - 2026-06-30
- 复权方式: 不复权
- 频率: event/report_period
- 单位: **元** (原始万元已 ×10000)
- 已知局限: 预告数据稀疏 (平均每行 ~18 只股票有值); WHF 的 NoticeNPMin 还混合了快报+正式财报, 本 matrix 仅预告单源

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/gild_cn_eq_stock_forecast_object10_eprofitfloor|gild forecast eprofitfloor]]: Gild 业绩预告预计净利下限
- [[raw/ricequant/cn_cs_forecast/README|RQ cn_cs_forecast]]: RQ 业绩预告

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_profitnotice_pit_net_parent_firm|pit_net_parent_firm]]: 预告归母净利 (调整后口径)
