# wind_cn_eq_stock_fininfo_bs_mrq_se

> 上游: [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: wind.AShareBalanceSheet MRQ - tot_shrhldr_eqy_excl_min_int
- 数据变形描述: OTV PIT event: ann=ann_dt, biz=report_period; Wind BS/MRQ direct field
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/bs/MRQ/README|MRQ]]
- raw 字段: wind_code, ann_dt, report_period, tot_shrhldr_eqy_excl_min_int
- 提取片段: raw[['wind_code','ann_dt','report_period','tot_shrhldr_eqy_excl_min_int']].dropna(...) -> pivot(ann=ann_dt,biz=report_period)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-06-30 - 2026-03-31
- 复权方式: 不复权
- 频率: event
- 已知局限: Wind BS/MRQ 原始报表值；消费端按 ann_date <= T 做 PIT 切片。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit|wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_undistributed_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp|wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp
- [[matrix/wind_cn_eq_stock_fininfo_is_q_net_profit|wind_cn_eq_stock_fininfo_is_q_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_q_net_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_net_profit|wind_cn_eq_stock_fininfo_is_ttm_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_net_profit
