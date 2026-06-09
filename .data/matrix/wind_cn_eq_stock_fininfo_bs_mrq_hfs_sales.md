# wind_cn_eq_stock_fininfo_bs_mrq_hfs_sales

> 上游: [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: wind.AShareBalanceSheet MRQ statement_type=408001000 - hfs_sales
- matrix 类型: raw_direct
- 数据变形描述: OTV PIT event: ann=ann_dt, biz=report_period; Wind BS/MRQ direct field filtered to consolidated current statement_type=408001000
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/bs/MRQ/README|MRQ]]
- raw 字段: wind_code, ann_dt, report_period, statement_type, hfs_sales
- 提取片段: filter statement_type=408001000; raw[['wind_code','ann_dt','report_period','hfs_sales']].dropna(...) -> pivot(ann=ann_dt,biz=report_period)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2011-12-31 - 2026-03-31
- 复权方式: 不复权
- 频率: event
- 已知局限: Wind BS/MRQ 原始报表时点值；消费端按 ann_date <= T 做 PIT 切片，债务组合等业务口径由消费端计算。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_lt_payable|wind_cn_eq_stock_fininfo_bs_mrq_lt_payable]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_lt_payable
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_oper_rev|wind_cn_eq_stock_fininfo_is_ttm_yoy_oper_rev]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_oper_rev
- [[matrix/wind_cn_eq_stock_fininfo_is_mrq_inc_tax|wind_cn_eq_stock_fininfo_is_mrq_inc_tax]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_mrq_inc_tax
- [[matrix/wind_cn_eq_stock_fininfo_is_q_net_profit_after_ded_nr_lp|wind_cn_eq_stock_fininfo_is_q_net_profit_after_ded_nr_lp]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_q_net_profit_after_ded_nr_lp
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_non_cur_liab_due_within_1y|wind_cn_eq_stock_fininfo_bs_mrq_non_cur_liab_due_within_1y]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_non_cur_liab_due_within_1y
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp|wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_bonds_payable|wind_cn_eq_stock_fininfo_bs_mrq_bonds_payable]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_bonds_payable
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_st_bonds_payable|wind_cn_eq_stock_fininfo_bs_mrq_st_bonds_payable]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_st_bonds_payable
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_tot_assets|wind_cn_eq_stock_fininfo_bs_mrq_tot_assets]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_tot_assets
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_lt_borrow|wind_cn_eq_stock_fininfo_bs_mrq_lt_borrow]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_lt_borrow
- [[matrix/wind_cn_eq_stock_fininfo_is_mrq_oper_profit|wind_cn_eq_stock_fininfo_is_mrq_oper_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_mrq_oper_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_q_less_oper_cost|wind_cn_eq_stock_fininfo_is_q_less_oper_cost]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_q_less_oper_cost
- [[matrix/wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event|wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_tot_liab|wind_cn_eq_stock_fininfo_bs_mrq_tot_liab]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_tot_liab
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_tradable_fin_liab|wind_cn_eq_stock_fininfo_bs_mrq_tradable_fin_liab]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_tradable_fin_liab
- [[matrix/wind_cn_eq_stock_fininfo_bs_mrq_st_borrow|wind_cn_eq_stock_fininfo_bs_mrq_st_borrow]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_bs_mrq_st_borrow
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_excl_min_int_inc|wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_excl_min_int_inc]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_excl_min_int_inc
- [[matrix/wind_cn_eq_stock_fininfo_is_ttm_net_profit|wind_cn_eq_stock_fininfo_is_ttm_net_profit]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_ttm_net_profit
- [[matrix/wind_cn_eq_stock_fininfo_is_q_oper_rev|wind_cn_eq_stock_fininfo_is_q_oper_rev]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_q_oper_rev
- [[matrix/wind_cn_eq_stock_fininfo_is_mrq_less_fin_exp|wind_cn_eq_stock_fininfo_is_mrq_less_fin_exp]]: 同 (源/大类/子类/类型) 不同 indicator: wind_cn_eq_stock_fininfo_is_mrq_less_fin_exp
