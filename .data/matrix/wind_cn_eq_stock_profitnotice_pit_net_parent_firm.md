# wind_cn_eq_stock_profitnotice_pit_net_parent_firm

> 上游: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]

## 1. 来源信息
- matrix 来源: wind.AShareProfitNotice
- matrix 类型: factor (衍生式)
- 数据变形描述: s_profitnotice_net_parent_firm × 10000 (万元→元); PIT ann=s_profitnotice_firstanndate, biz=s_profitnotice_period; 过滤 ann-biz >= -90d
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]
- raw 字段: wind_code, s_profitnotice_firstanndate, s_profitnotice_period, s_profitnotice_net_parent_firm
- 提取片段: net_parent_firm × 10000; ann-biz >= -90d

## 3. 使用限制 + 数据局限
- 适用范围: A 股业绩预告归母净利润 (PIT)
- 时间范围: 2000-06-30 - 2026-06-30
- 单位: **元** (原始万元已 ×10000)
- 已知局限: 同 netprofitmin

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待补充)
### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_profitnotice_pit_netprofitmin|pit_netprofitmin]]: 预告净利下限
