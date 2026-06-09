# wind_cn_eq_stock_fininfo_is_q_net_profit_after_ded_nr_lp

> 上游: [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_stock_fininfo/is/Q — net_profit_after_ded_nr_lp
- matrix 类型: raw_direct
- 数据变形描述: OTV dual-index pivot ann_dt/report_period x wind_code -> field; filter statement_type=408001000 when available
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v1 (更新原因: legacy_single_factors_daily strict Wind financial PIT inputs)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/Q/README|Q]]
- raw 字段: wind_code, ann_dt, report_period, statement_type, net_profit_after_ded_nr_lp
- 提取片段: read all yearly partitions <= current year; filter statement_type=408001000; pivot field by ann_dt/report_period

## 3. 使用限制 + 数据局限
- 适用范围: Wind A 股财务旧版公式/legacy 样本口径排查；不作为正式 PIT 财务因子输入
- 时间范围: 2002-09-30 - 2026-03-31
- 复权方式: 不复权
- 频率: quarterly_report_pit
- 已知局限: matrix 仅机械透视已落地 Wind 财务 raw 分区字段, 不做因子层同比/环比/TTM 等业务处理; 财务矩阵 index 为 MultiIndex(ann_date, biz_date); Wind 财务 raw 为追溯修正后的快照语义, `actual_ann_dt` 可暴露修正实际公告日, 但本 matrix 未恢复修正前历史版本, 也不能用 `ann_dt` 单独证明严格 PIT; Wind 财务 raw 的 Q 目录已经按源内单季口径落地; 本 matrix 不再二次做季度差分。正式 A 股财务因子应优先使用 [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl|RQ cn_cs_fin PIT matrix]], Wind 仅用于旧版公式和异常点对照。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl|ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl]]: RQ PIT 全版本扣非净利润, 正式财务因子优先源

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_oper_rev|wind_cn_eq_stock_fininfo_is_ttm_yoy_oper_rev]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_oper_rev
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp|wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp
- [[matrix/wind_cn_eq_stock_fininfo_is_q_less_oper_cost|wind_cn_eq_stock_fininfo_is_q_less_oper_cost]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_q_less_oper_cost
- [[matrix/wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event|wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_excl_min_int_inc|wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_excl_min_int_inc]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_excl_min_int_inc
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_net_profit|wind_cn_eq_stock_fininfo_is_ttm_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_net_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_q_oper_rev|wind_cn_eq_stock_fininfo_is_q_oper_rev]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_q_oper_rev
