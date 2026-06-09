# wind_cn_eq_stock_fininfo_is_q_less_oper_cost

> 上游: [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_fininfo/is/Q - less_oper_cost
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=ann_dt, biz=report_period; Wind IS/Q 营业成本单季值
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/Q/README|Q]]
- raw 字段: wind_code, ann_dt, report_period, less_oper_cost
- 提取片段: raw[['wind_code','ann_dt','report_period','less_oper_cost']].dropna(subset=['ann_dt','report_period','less_oper_cost']) -> pivot(ann=ann_dt,biz=report_period)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1993-03-31 - 2026-03-31
- 复权方式: 不复权
- 频率: event
- 已知局限: Wind IS/Q 为供应商/上游单季差分口径；matrix 只保存原始事件字段，不做日频 ffill。用于 legacy_single_factors_daily 旧财务 Q 链路候选复现。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_oper_rev|wind_cn_eq_stock_fininfo_is_ttm_yoy_oper_rev]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_oper_rev
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp|wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp
- [[matrix/wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event|wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_excl_min_int_inc|wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_excl_min_int_inc]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_excl_min_int_inc
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_net_profit|wind_cn_eq_stock_fininfo_is_ttm_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_net_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_q_oper_rev|wind_cn_eq_stock_fininfo_is_q_oper_rev]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_q_oper_rev
