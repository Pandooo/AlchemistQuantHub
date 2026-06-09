# wind_cn_eq_stock_profitexpress_event_oper_profit

> 上游: [[raw/wind/cn_eq_stock_profitexpress/README|cn_eq_stock_profitexpress]]

## 1. 来源信息
- matrix 来源: wind.AShareProfitExpress
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=actual_ann_dt, biz=report_period, field=oper_profit
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitexpress/README|cn_eq_stock_profitexpress]]
- raw 字段: w, i, n, d, _, c, o, d, e, ,,  , a, c, t, u, a, l, _, a, n, n, _, d, t, ,,  , r, e, p, o, r, t, _, p, e, r, i, o, d, ,,  , o, p, e, r, _, p, r, o, f, i, t
- 提取片段: (无)

## 3. 使用限制 + 数据局限
- 适用范围: A 股快报披露股票
- 时间范围: 2004-12-31 - 2026-03-31
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_profitexpress_event_net_profit|wind_cn_eq_stock_profitexpress_event_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_profitexpress_event_net_profit
- [[matrix/wind_cn_eq_stock_profitexpress_event_oper_rev|wind_cn_eq_stock_profitexpress_event_oper_rev]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_profitexpress_event_oper_rev
- [[matrix/wind_cn_eq_stock_profitexpress_ann_event|wind_cn_eq_stock_profitexpress_ann_event]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_profitexpress_ann_event
