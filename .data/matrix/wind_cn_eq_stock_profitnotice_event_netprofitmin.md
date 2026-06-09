# wind_cn_eq_stock_profitnotice_event_netprofitmin

> 上游: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]

## 1. 来源信息
- matrix 来源: wind.AShareProfitNotice
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=s_profitnotice_firstanndate, biz=s_profitnotice_period, field=s_profitnotice_netprofitmin
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]]
- raw 字段: w, i, n, d, _, c, o, d, e, ,,  , s, _, p, r, o, f, i, t, n, o, t, i, c, e, _, f, i, r, s, t, a, n, n, d, a, t, e, ,,  , s, _, p, r, o, f, i, t, n, o, t, i, c, e, _, p, e, r, i, o, d, ,,  , s, _, p, r, o, f, i, t, n, o, t, i, c, e, _, n, e, t, p, r, o, f, i, t, m, i, n
- 提取片段: (无)

## 3. 使用限制 + 数据局限
- 适用范围: A 股预告披露股票
- 时间范围: 2000-06-30 - 2027-12-31
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_profitnotice_firstann_event|wind_cn_eq_stock_profitnotice_firstann_event]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_profitnotice_firstann_event
