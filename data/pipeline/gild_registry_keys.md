# gild registry key 完整清单 (机读)

> 本节为 align 审计兼容层: data_pipeline/CATALOG.md 主表用聚合列表可读性强, 此处列全部完整 key 便于 grep 命中.
> 字段源: data_pipeline/registry.yaml, 由 audit 脚本与此同步.


| registry key | cache_dir | date_col | asset_col |
|--------------|-----------|----------|-----------|
| `gild_cn_eq_stock_basicinfo` | `.cache/gild/cn_eq_stock_basicinfo/` | `listeddate` | `secucode` |
| `gild_cn_fund_basicinfo` | `.cache/gild/cn_fund_basicinfo/` | `establishmentdate` | `secucode` |
| `gild_cn_eq_index_basicinfo` | `.cache/gild/cn_eq_index_basicinfo/` | `None` | `secucode` |
| `gild_cn_eq_stock_fininfo_bs` | `.cache/gild/cn_eq_stock_fininfo/bs/MRQ/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_fin_derived` | `.cache/gild/cn_eq_stock_fininfo/fin_derived/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_is` | `.cache/gild/cn_eq_stock_fininfo/is/MRQ/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_cf` | `.cache/gild/cn_eq_stock_fininfo/cf/MRQ/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_bs_mrq` | `.cache/gild/cn_eq_stock_fininfo_wind/bs/MRQ/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_bs_mrq_yoy` | `.cache/gild/cn_eq_stock_fininfo_wind/bs/MRQ_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_is_mrq` | `.cache/gild/cn_eq_stock_fininfo_wind/is/MRQ/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_is_q` | `.cache/gild/cn_eq_stock_fininfo_wind/is/Q/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_is_ttm` | `.cache/gild/cn_eq_stock_fininfo_wind/is/TTM/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_is_q_yoy` | `.cache/gild/cn_eq_stock_fininfo_wind/is/Q_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_is_ttm_yoy` | `.cache/gild/cn_eq_stock_fininfo_wind/is/TTM_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_is_mrq_yoy` | `.cache/gild/cn_eq_stock_fininfo_wind/is/MRQ_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_cf_mrq` | `.cache/gild/cn_eq_stock_fininfo_wind/cf/MRQ/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_cf_q` | `.cache/gild/cn_eq_stock_fininfo_wind/cf/Q/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_cf_ttm` | `.cache/gild/cn_eq_stock_fininfo_wind/cf/TTM/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_cf_q_yoy` | `.cache/gild/cn_eq_stock_fininfo_wind/cf/Q_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_cf_ttm_yoy` | `.cache/gild/cn_eq_stock_fininfo_wind/cf/TTM_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_wind_cf_mrq_yoy` | `.cache/gild/cn_eq_stock_fininfo_wind/cf/MRQ_YOY/` | `enddate` | `secucode` |
| `gild_cn_fund_portfolio` | `.cache/gild/cn_fund_portfolio/` | `reportdate` | `fundcode` |
| `gild_cn_fund_nav` | `.cache/gild/cn_fund_nav/` | `enddate` | `fundcode` |
| `gild_cn_fund_share` | `.cache/gild/cn_fund_share/` | `enddate` | `fundcode` |
| `gild_cn_fund_asset_allocation` | `.cache/gild/cn_fund_asset_allocation/` | `reportdate` | `fundcode` |
| `gild_cn_fund_manager` | `.cache/gild/cn_fund_manager/` | `accessiondate` | `fundcode` |
| `gild_cn_eq_index_members` | `.cache/gild/cn_eq_index_members/` | `indate` | `indexcode` |
| `gild_cn_eq_index_weight` | `.cache/gild/cn_eq_index_weight/` | `enddate` | `indexcode` |
| `gild_cn_eq_stock_suspension` | `.cache/gild/cn_eq_stock_suspension/` | `suspenddate` | `secucode` |
| `gild_cn_macro_data_key_macro` | `.cache/gild/cn_macro_data/` | `enddate` | `None` |
| `gild_cn_eq_stock_fininfo_notes_bs` | `.cache/gild/cn_eq_stock_fininfo/notes_bs/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_notes_is` | `.cache/gild/cn_eq_stock_fininfo/notes_is/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_is_q` | `.cache/gild/cn_eq_stock_fininfo/is/Q/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_cf_q` | `.cache/gild/cn_eq_stock_fininfo/cf/Q/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_is_ttm` | `.cache/gild/cn_eq_stock_fininfo/is/TTM/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_cf_ttm` | `.cache/gild/cn_eq_stock_fininfo/cf/TTM/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_is_h` | `.cache/gild/cn_eq_stock_fininfo/is/H/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_cf_h` | `.cache/gild/cn_eq_stock_fininfo/cf/H/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_is_q_yoy` | `.cache/gild/cn_eq_stock_fininfo/is/Q_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_cf_q_yoy` | `.cache/gild/cn_eq_stock_fininfo/cf/Q_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_is_mrq_yoy` | `.cache/gild/cn_eq_stock_fininfo/is/MRQ_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_cf_mrq_yoy` | `.cache/gild/cn_eq_stock_fininfo/cf/MRQ_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_is_ttm_yoy` | `.cache/gild/cn_eq_stock_fininfo/is/TTM_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_cf_ttm_yoy` | `.cache/gild/cn_eq_stock_fininfo/cf/TTM_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_is_h_yoy` | `.cache/gild/cn_eq_stock_fininfo/is/H_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_cf_h_yoy` | `.cache/gild/cn_eq_stock_fininfo/cf/H_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_fininfo_bs_mrq_yoy` | `.cache/gild/cn_eq_stock_fininfo/bs/MRQ_YOY/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_st` | `.cache/gild/cn_eq_stock_st/` | `specialtradetime` | `secucode` |
| `gild_cn_eq_stock_industry` | `.cache/gild/cn_eq_stock_industry/` | `infopubldate` | `secucode` |
| `gild_cn_macro_indicators_meta` | `.cache/gild/cn_macro_indicators/` | `begindate` | `indicatorcode` |
| `gild_cn_macro_indicators_tree` | `.cache/gild/cn_macro_indicators/` | `None` | `nodecode` |
| `gild_cn_eq_stock_express` | `.cache/gild/cn_eq_stock_express/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_forecast` | `.cache/gild/cn_eq_stock_forecast/` | `enddate` | `secucode` |
| `gild_cn_fut_wr_stat` | `.cache/gild/cn_fut_wr_stat/` | `enddate` | `optioncode` |
| `gild_cn_eq_stock_exec_holdings` | `.cache/gild/cn_eq_stock_exec_holdings/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_reward_stat` | `.cache/gild/cn_eq_stock_reward_stat/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_leader_position` | `.cache/gild/cn_eq_stock_leader_position/` | `beginningdate` | `secucode` |
| `gild_cn_eq_stock_top10holders` | `.cache/gild/cn_eq_stock_top10holders/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_holdnum` | `.cache/gild/cn_eq_stock_holdnum/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_analyst_rating` | `.cache/gild/cn_eq_stock_analyst_rating/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_analyst_target_price` | `.cache/gild/cn_eq_stock_analyst_target_price/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_freefloat` | `.cache/gild/cn_eq_stock_freefloat/` | `changedate` | `secucode` |
| `gild_cn_eq_stock_sharestru` | `.cache/gild/cn_eq_stock_sharestru/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_valuation_1d` | `.cache/gild/cn_eq_stock_valuation_1d/` | `tradingday` | `secucode` |
| `gild_cn_fi_index_basicinfo` | `.cache/gild/cn_fi_index_basicinfo/` | `pub_date` | `secu_code` |
| `gild_cn_macro_gdp` | `.cache/gild/cn_macro_gdp/` | `enddate` | `None` |
| `gild_cn_macro_price` | `.cache/gild/cn_macro_price/` | `enddate` | `None` |
| `gild_cn_eq_index_quote` | `.cache/gild/cn_eq_index_quote/` | `trading_day` | `secu_code` |
| `gild_cn_eq_index_valuation` | `.cache/gild/cn_eq_index_valuation/` | `trading_day` | `secu_code` |
| `gild_cn_fi_ccdc_index` | `.cache/gild/cn_fi_ccdc_index/` | `trading_day` | `secu_code` |
| `gild_cn_fi_rate` | `.cache/gild/cn_fi_rate/` | `end_date` | `None` |
| `gild_cn_fi_index_quote` | `.cache/gild/cn_fi_index_quote/` | `trading_day` | `secu_code` |
| `gild_cn_bond_convert` | `.cache/gild/cn_bond_convert/` | `bond_listed_date` | `bond_code` | **待落地** |
| `gild_cn_macro_key_series` | `.cache/gild/cn_macro_key_series/` | `end_date` | `indicator_code` |
| `gild_cn_eq_stock_dividinfo` | `.cache/gild/cn_eq_stock_dividinfo/` | `enddate` | `secucode` |
| `gild_cn_eq_stock_adj_factor` | `.cache/gild/cn_eq_stock_adj_factor/` | `ex_divi_date` | `secu_code` |
| `gild_cn_eq_stock_quote_1d` | `.cache/gild/cn_eq_stock_quote_1d/` | `trading_day` | `secu_code` |
| `gild_cn_eq_stock_price_limit` | `.cache/gild/cn_eq_stock_price_limit/` | `trading_day` | `secu_code` |
| `gild_hk_eq_stock_basicinfo` | `.cache/gild/hk_eq_stock_basicinfo/` | `listeddate` | `secucode` |
| `gild_hk_eq_stock_adj_factor` | `.cache/gild/hk_eq_stock_adj_factor/` | `exdate` | `secucode` |
| `gild_hk_eq_stock_quote_1d` | `.cache/gild/hk_eq_stock_quote_1d/` | `tradingday` | `secucode` |
| `gild_hk_eq_stock_valuation_1d` | `.cache/gild/hk_eq_stock_valuation_1d/` | `tradingday` | `secucode` |
| `gild_hk_eq_stock_fininfo_bs` | `.cache/gild/hk_eq_stock_fininfo/bs/` | `enddate` | `secucode` |
| `gild_hk_eq_stock_fininfo_is` | `.cache/gild/hk_eq_stock_fininfo/is/` | `enddate` | `secucode` |
| `gild_hk_eq_stock_fininfo_cf` | `.cache/gild/hk_eq_stock_fininfo/cf/` | `enddate` | `secucode` |
| `gild_hk_eq_stock_fininfo_fin_index` | `.cache/gild/hk_eq_stock_fininfo/fin_index/` | `enddate` | `secucode` |
| `gild_hk_eq_index_members` | `.cache/gild/hk_eq_index_members/` | `indate` | `indexcode` |
| `gild_cn_cm_opt_iv` | `.cache/gild/cn_cm_opt_iv/` | `trade_date` | `contract_code` |
| `gild_cn_eq_index_capflow_1d` | `.cache/gild/cn_eq_index_capflow_1d/` | `trading_day` | `index_code` |
| `gild_cn_eq_stock_toplist_1d` | `.cache/gild/cn_eq_stock_toplist_1d/` | `trading_day` | `secu_code` |
| `gild_cn_eq_stock_blocktrade_1d` | `.cache/gild/cn_eq_stock_blocktrade_1d/` | `trading_day` | `secu_code` |
| `gild_cn_eq_stock_capflow_1d` | `.cache/gild/cn_eq_stock_capflow_1d/` | `trading_day` | `secu_code` |
| `gild_cn_eq_stock_margin_stat_1d` | `.cache/gild/cn_eq_stock_margin_stat_1d/` | `trading_day` | — (全市场) |
| `gild_cn_fund_portfolio_detail` | `.cache/gild/cn_fund_portfolio_detail/` | `reportdate` | `fundcode` |
| `gild_cn_fund_bond_portfolio_detail` | `.cache/gild/cn_fund_bond_portfolio_detail/` | `reportdate` | `fund_code` |
| `gild_cn_fund_future_portfolio_detail` | `.cache/gild/cn_fund_future_portfolio_detail/` | `reportdate` | `fund_code` |
| `gild_hk_eq_stock_industry` | `.cache/gild/hk_eq_stock_industry/` | `excutedate` | `secucode` |
| `gild_cn_cm_fut_variety` | `.cache/gild/cn_cm_fut_variety/` | `None` (快照) | `trading_code` |
| `gild_cn_cm_fut_contract` | `.cache/gild/cn_cm_fut_contract/` | `effective_date` | `contract_code` |
| `gild_cn_cm_fut_quote_1d` | `.cache/gild/cn_cm_fut_quote_1d/` | `trade_date` | `contract_code` |
| `gild_cn_eq_fut_quote_1d` | `.cache/gild/cn_eq_fut_quote_1d/` | `trade_date` | `contract_code` |
| `gild_cn_eq_fut_member_rank` | `.cache/gild/cn_eq_fut_member_rank/` | `trade_date` | `contract_code` |
| `gild_cn_eq_opt_quote_1d` | `.cache/gild/cn_eq_opt_quote_1d/` | `trade_date` | `contract_code` |
| `gild_cn_eq_opt_greeks_1d` | `.cache/gild/cn_eq_opt_greeks_1d/` | `trade_date` | `contract_code` |
| `gild_cn_eq_stock_consensus` | `.cache/gild/cn_eq_stock_consensus/` | `caldate` | `secucode` |
| `gild_cn_eq_stock_profit_forecast` | `.cache/gild/cn_eq_stock_profit_forecast/` | `writingdate` | `secucode` |
| `gild_cn_eq_stock_suppcust` | `.cache/gild/cn_eq_stock_suppcust/` | `enddate` | `secucode` |
| `gild_us_eq_stock_basicinfo` | `.cache/gild/us_eq_stock_basicinfo/` | `listeddate` | `secucode` |
| `gild_us_eq_stock_quote_1d` | `.cache/gild/us_eq_stock_quote_1d/` | `tradingday` | `secucode` |
