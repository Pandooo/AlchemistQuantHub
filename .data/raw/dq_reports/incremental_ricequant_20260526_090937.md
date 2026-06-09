# 数据质量检测报告

> 时间: 2026-05-26 09:09:37 | 模式: incremental | 范围: ricequant

## 总评

| 数据源 | 检查项 | 状态 | 说明 |
|--------|--------|------|------|
| rq_cn_cs_instrument | 重复记录 | FAIL | 检测到 2 条重复记录 (0 组) |
| rq_cn_etf_instrument | 重复记录 | FAIL | 检测到 2 条重复记录 (0 组) |
| rq_cn_indx_instrument | 重复记录 | FAIL | 检测到 2 条重复记录 (0 组) |
| rq_cn_fut_instrument | 重复记录 | PASS | 无重复记录 |
| rq_cn_opt_instrument | 重复记录 | PASS | 无重复记录 |
| rq_cn_cb_instrument | 重复记录 | PASS | 无重复记录 |
| rq_cn_lof_instrument | 重复记录 | PASS | 无重复记录 |
| rq_cn_fund_instrument | 重复记录 | PASS | 无重复记录 |
| rq_cn_spot_instrument | 重复记录 | PASS | 无重复记录 |
| rq_cn_repo_instrument | 重复记录 | PASS | 无重复记录 |
| rq_cn_reits_instrument | 重复记录 | PASS | 无重复记录 |
| rq_cn_trading_calendar | 指标数量变化 | PASS | 指标数量稳定 (0 列) |
| rq_cn_cs_quote_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 5,207) |
| rq_cn_cs_quote_1d | 指标数量变化 | PASS | 指标数量稳定 (11 列) |
| rq_cn_cs_quote_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_adj_factor | 资产数量变化 | FAIL | 最近期资产数下降 43.5% |
| rq_cn_cs_adj_factor | 指标数量变化 | WARN | 最新期减少 1 个指标: ex_end_date |
| rq_cn_cs_adj_factor | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_fin_bs_all | 资产数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_fin_bs_all | 指标数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_fin_bs_all | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_fin_is_all | 资产数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_fin_is_all | 指标数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_fin_is_all | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_performance | 资产数量变化 | FAIL | 最近期资产数下降 16.7% |
| rq_cn_cs_performance | 指标数量变化 | PASS | 指标数量稳定 (29 列) |
| rq_cn_cs_performance | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_forecast | 资产数量变化 | FAIL | 最近期资产数下降 9.1% |
| rq_cn_cs_forecast | 指标数量变化 | FAIL | 最新期减少 4 个指标: forecast_earning_floor, forecast_earning_ceiling, forecast_eps_floor, forecast_eps_ceiling, net_profit_yoy_const_forecast |
| rq_cn_cs_forecast | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_factor_valuation_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 5,207) |
| rq_cn_cs_factor_valuation_1d | 指标数量变化 | FAIL | 最新期减少 6 个指标: pe_ratio_ttm, pb_ratio_lyr, ps_ratio_ttm, market_cap, a_share_market_val |
| rq_cn_cs_factor_valuation_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_factor_profitability_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 5,207) |
| rq_cn_cs_factor_profitability_1d | 指标数量变化 | FAIL | 最新期减少 5 个指标: return_on_equity_ttm, return_on_asset_net_profit_ttm, net_profit_margin_ttm, gross_profit_margin_ttm, inc_revenue_ttm |
| rq_cn_cs_factor_profitability_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_factor_technical_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 5,207) |
| rq_cn_cs_factor_technical_1d | 指标数量变化 | FAIL | 最新期减少 8 个指标: REVS5, REVS10, REVS20, REVS60, REVS120 |
| rq_cn_cs_factor_technical_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_shares_1d | 资产数量变化 | WARN | 最近期资产数轻微下降 |
| rq_cn_cs_shares_1d | 指标数量变化 | PASS | 指标数量稳定 (7 列) |
| rq_cn_cs_shares_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_dividend | 资产数量变化 | FAIL | 最近期资产数下降 4.0% |
| rq_cn_cs_dividend | 指标数量变化 | WARN | 最新期减少 1 个指标: declaration_announcement_date |
| rq_cn_cs_dividend | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_suspended_1d | 资产数量变化 | FAIL | 最近期资产数下降 15.8% |
| rq_cn_cs_suspended_1d | 指标数量变化 | PASS | 指标数量稳定 (1 列) |
| rq_cn_cs_suspended_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_st | 资产数量变化 | PASS | 资产数量稳定 (最新 263) |
| rq_cn_cs_st | 指标数量变化 | PASS | 指标数量稳定 (1 列) |
| rq_cn_cs_st | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_turnover_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 5,207) |
| rq_cn_cs_turnover_1d | 指标数量变化 | PASS | 指标数量稳定 (6 列) |
| rq_cn_cs_turnover_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_industry | 重复记录 | FAIL | 检测到 10414 条重复记录 (5207 组) |
| rq_cn_indx_component | 资产数量变化 | FAIL | 最近期资产数下降 81.6% |
| rq_cn_indx_component | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_indx_component | 重复记录 | PASS | 无重复记录 |
| rq_cn_indx_weight | 资产数量变化 | PASS | 资产数量稳定 (最新 5,218) |
| rq_cn_indx_weight | 指标数量变化 | PASS | 指标数量稳定 (3 列) |
| rq_cn_indx_weight | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_margin_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 3,470) |
| rq_cn_cs_margin_1d | 指标数量变化 | PASS | 指标数量稳定 (9 列) |
| rq_cn_cs_margin_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_connect_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 3,750) |
| rq_cn_cs_connect_1d | 指标数量变化 | WARN | 日期数不足 (1) |
| rq_cn_cs_connect_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_incentive_plan | 资产数量变化 | FAIL | 最近期资产数下降 50.0% |
| rq_cn_cs_incentive_plan | 指标数量变化 | PASS | 指标数量稳定 (8 列) |
| rq_cn_cs_incentive_plan | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_allotment | 资产数量变化 | PASS | 资产数量稳定 (最新 1) |
| rq_cn_cs_allotment | 指标数量变化 | WARN | 日期数不足 (1) |
| rq_cn_cs_allotment | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_buy_back | 资产数量变化 | FAIL | 最近期资产数下降 50.0% |
| rq_cn_cs_buy_back | 指标数量变化 | PASS | 指标数量稳定或增加 (22 列) |
| rq_cn_cs_buy_back | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_private_placement | 资产数量变化 | FAIL | 最近期资产数下降 50.0% |
| rq_cn_cs_private_placement | 指标数量变化 | PASS | 指标数量稳定 (7 列) |
| rq_cn_cs_private_placement | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_restricted_shares | 资产数量变化 | FAIL | 最近期资产数下降 62.5% |
| rq_cn_cs_restricted_shares | 指标数量变化 | PASS | 指标数量稳定 (7 列) |
| rq_cn_cs_restricted_shares | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_leader_shares | 资产数量变化 | FAIL | 最近期资产数下降 27.9% |
| rq_cn_cs_leader_shares | 指标数量变化 | PASS | 指标数量稳定 (9 列) |
| rq_cn_cs_leader_shares | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_main_shareholder | 资产数量变化 | FAIL | 最近期资产数下降 66.7% |
| rq_cn_cs_main_shareholder | 指标数量变化 | PASS | 指标数量稳定 (8 列) |
| rq_cn_cs_main_shareholder | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_holder_number | 资产数量变化 | FAIL | 最近期资产数下降 15.8% |
| rq_cn_cs_holder_number | 指标数量变化 | PASS | 指标数量稳定 (7 列) |
| rq_cn_cs_holder_number | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_announcement | 资产数量变化 | FAIL | 最近期资产数下降 34.9% |
| rq_cn_cs_announcement | 指标数量变化 | PASS | 指标数量稳定 (10 列) |
| rq_cn_cs_announcement | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_staff_count | 资产数量变化 | FAIL | 最近期资产数下降 66.7% |
| rq_cn_cs_staff_count | 指标数量变化 | PASS | 指标数量稳定 (3 列) |
| rq_cn_cs_staff_count | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_block_trade | 资产数量变化 | FAIL | 最近期资产数下降 26.9% |
| rq_cn_cs_block_trade | 指标数量变化 | PASS | 指标数量稳定 (6 列) |
| rq_cn_cs_block_trade | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_dividend_info | 资产数量变化 | FAIL | 最近期资产数下降 87.5% |
| rq_cn_cs_dividend_info | 指标数量变化 | WARN | 最新期减少 1 个指标: ex_dividend_date, dividend_bonus_share, dividend_cash_before_tax, effective_date |
| rq_cn_cs_dividend_info | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_investor_ra | 资产数量变化 | FAIL | 最近期资产数下降 97.1% |
| rq_cn_cs_investor_ra | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_cs_investor_ra | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_capital_flow_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 5,191) |
| rq_cn_cs_capital_flow_1d | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_cs_capital_flow_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_vwap_1d | 资产数量变化 | FAIL | 最近期资产数下降 100.0% |
| rq_cn_cs_vwap_1d | 指标数量变化 | WARN | 最新期减少 1 个指标: secu_code |
| rq_cn_cs_vwap_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_connect_holding | 资产数量变化 | WARN | 最近期资产数轻微下降 |
| rq_cn_cs_connect_holding | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_cs_connect_holding | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_special_treatment | 资产数量变化 | FAIL | 最近期资产数下降 97.4% |
| rq_cn_cs_special_treatment | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_cs_special_treatment | 重复记录 | FAIL | 检测到 7594 条重复记录 (1101 组) |
| rq_cn_cs_symbol_change | 资产数量变化 | FAIL | 最近期资产数下降 97.3% |
| rq_cn_cs_symbol_change | 指标数量变化 | PASS | 指标数量稳定 (3 列) |
| rq_cn_cs_symbol_change | 重复记录 | FAIL | 检测到 27154 条重复记录 (5526 组) |
| rq_cn_cs_basic_info | 重复记录 | FAIL | 检测到 11094 条重复记录 (5547 组) |
| rq_cn_cs_concept | 重复记录 | FAIL | 检测到 137450 条重复记录 (5148 组) |
| rq_cn_cs_industry_sws | 重复记录 | FAIL | 检测到 9156 条重复记录 (4578 组) |
| rq_cn_cs_industry_zx | 重复记录 | FAIL | 检测到 8384 条重复记录 (4192 组) |
| rq_cn_cs_margin_eligible | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_audit_opinion | 资产数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_audit_opinion | 指标数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_audit_opinion | 重复记录 | FAIL | 检测到 18458 条重复记录 (9212 组) |
| rq_cn_cs_dividend_amount | 资产数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_dividend_amount | 指标数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_dividend_amount | 重复记录 | FAIL | 检测到 4522 条重复记录 (1838 组) |
| rq_cn_cs_forecast_date | 资产数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_forecast_date | 指标数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_forecast_date | 重复记录 | FAIL | 检测到 10406 条重复记录 (5203 组) |
| rq_cn_cs_consensus_price | 资产数量变化 | FAIL | 最近期资产数下降 36.6% |
| rq_cn_cs_consensus_price | 指标数量变化 | PASS | 指标数量稳定 (11 列) |
| rq_cn_cs_consensus_price | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_consensus_comp | 资产数量变化 | PASS | 资产数量稳定 (最新 2,675) |
| rq_cn_cs_consensus_comp | 指标数量变化 | PASS | 指标数量稳定 (70 列) |
| rq_cn_cs_consensus_comp | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_consensus_indicator | 资产数量变化 | FAIL | 最近期资产数下降 11.5% |
| rq_cn_cs_consensus_indicator | 指标数量变化 | WARN | 最新期减少 2 个指标: net_profit_t1, net_profit_t2, revenue_t, revenue_t1, revenue_t2 |
| rq_cn_cs_consensus_indicator | 重复记录 | FAIL | 检测到 160 条重复记录 (80 组) |
| rq_cn_cs_abnormal | 资产数量变化 | FAIL | 最近期资产数下降 6.7% |
| rq_cn_cs_abnormal | 指标数量变化 | PASS | 指标数量稳定 (11 列) |
| rq_cn_cs_abnormal | 重复记录 | FAIL | 检测到 4965 条重复记录 (2303 组) |
| rq_cn_cs_consensus_change | 资产数量变化 | FAIL | 最近期资产数下降 51.4% |
| rq_cn_cs_consensus_change | 指标数量变化 | PASS | 指标数量稳定 (4 列) |
| rq_cn_cs_consensus_change | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_consensus_momentum | 资产数量变化 | WARN | 最近期资产数轻微下降 |
| rq_cn_cs_consensus_momentum | 指标数量变化 | PASS | 指标数量稳定 (54 列) |
| rq_cn_cs_consensus_momentum | 重复记录 | FAIL | 检测到 232914 条重复记录 (116457 组) |
| rq_cn_cs_consensus_exceed | 资产数量变化 | FAIL | 最近期资产数下降 48.0% |
| rq_cn_cs_consensus_exceed | 指标数量变化 | PASS | 指标数量稳定或增加 (16 列) |
| rq_cn_cs_consensus_exceed | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_split | 资产数量变化 | FAIL | 最近期资产数下降 12.5% |
| rq_cn_cs_split | 指标数量变化 | PASS | 指标数量稳定 (6 列) |
| rq_cn_cs_split | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_industry_change | 重复记录 | FAIL | 检测到 23638 条重复记录 (5508 组) |
| rq_cn_cs_auction_1d | 资产数量变化 | FAIL | 最近期资产数下降 4.0% |
| rq_cn_cs_auction_1d | 指标数量变化 | PASS | 指标数量稳定 (4 列) |
| rq_cn_cs_auction_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_open_auction | 资产数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_open_auction | 指标数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cs_open_auction | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_abnormal_detail | 资产数量变化 | FAIL | 最近期资产数下降 6.7% |
| rq_cn_cs_abnormal_detail | 指标数量变化 | PASS | 指标数量稳定 (8 列) |
| rq_cn_cs_abnormal_detail | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_margin_stocks | 重复记录 | PASS | 无重复记录 |
| rq_cn_cs_connect_quota_sh_to_hk | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_cs_connect_quota_hk_to_sh | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_cs_connect_quota_sz_to_hk | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_cs_connect_quota_hk_to_sz | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_indx_quote_1d | 资产数量变化 | FAIL | 最近期资产数下降 13.8% |
| rq_cn_indx_quote_1d | 指标数量变化 | PASS | 指标数量稳定 (8 列) |
| rq_cn_indx_quote_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_indx_indicator | 资产数量变化 | PASS | 资产数量稳定 (最新 157) |
| rq_cn_indx_indicator | 指标数量变化 | FAIL | 最新期减少 5 个指标: pe_ttm, pe_lyr, pb_ttm, pb_lyr, pb_lf |
| rq_cn_indx_indicator | 重复记录 | PASS | 无重复记录 |
| rq_cn_indx_factor_exposure | 资产数量变化 | PASS | 资产数量稳定 (最新 4,306) |
| rq_cn_indx_factor_exposure | 指标数量变化 | PASS | 指标数量稳定 (43 列) |
| rq_cn_indx_factor_exposure | 重复记录 | PASS | 无重复记录 |
| rq_cn_indx_weight_ex_000300 | 资产数量变化 | PASS | 资产数量稳定 (最新 300) |
| rq_cn_indx_weight_ex_000300 | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_indx_weight_ex_000300 | 重复记录 | PASS | 无重复记录 |
| rq_cn_indx_weight_ex_000905 | 资产数量变化 | PASS | 资产数量稳定 (最新 500) |
| rq_cn_indx_weight_ex_000905 | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_indx_weight_ex_000905 | 重复记录 | PASS | 无重复记录 |
| rq_cn_indx_weight_ex_000852 | 资产数量变化 | PASS | 资产数量稳定 (最新 1,000) |
| rq_cn_indx_weight_ex_000852 | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_indx_weight_ex_000852 | 重复记录 | PASS | 无重复记录 |
| rq_cn_indx_weight_ex_000016 | 资产数量变化 | PASS | 资产数量稳定 (最新 50) |
| rq_cn_indx_weight_ex_000016 | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_indx_weight_ex_000016 | 重复记录 | PASS | 无重复记录 |
| rq_cn_indx_weight_ex_000688 | 资产数量变化 | PASS | 资产数量稳定 (最新 50) |
| rq_cn_indx_weight_ex_000688 | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_indx_weight_ex_000688 | 重复记录 | PASS | 无重复记录 |
| rq_cn_fund_nav | 资产数量变化 | WARN | 最近期资产数轻微下降 |
| rq_cn_fund_nav | 指标数量变化 | PASS | 指标数量稳定 (7 列) |
| rq_cn_fund_nav | 重复记录 | FAIL | 检测到 4024265 条重复记录 (1696 组) |
| rq_cn_cb_quote_1d | 资产数量变化 | WARN | 环比下降 3.2% |
| rq_cn_cb_quote_1d | 指标数量变化 | PASS | 指标数量稳定 (11 列) |
| rq_cn_cb_quote_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cb_indicators_1d | 资产数量变化 | WARN | 最近期资产数轻微下降; 环比下降 5.9% |
| rq_cn_cb_indicators_1d | 指标数量变化 | PASS | 指标数量稳定 (29 列) |
| rq_cn_cb_indicators_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cb_conversion_price | 资产数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cb_conversion_price | 指标数量变化 | WARN | 日期数不足 (0) |
| rq_cn_cb_conversion_price | 重复记录 | FAIL | 检测到 5618 条重复记录 (1040 组) |
| rq_cn_cb_conversion_info | 资产数量变化 | FAIL | 最近期资产数下降 13.0% |
| rq_cn_cb_conversion_info | 指标数量变化 | PASS | 指标数量稳定 (8 列) |
| rq_cn_cb_conversion_info | 重复记录 | FAIL | 检测到 106260 条重复记录 (1054 组) |
| rq_cn_cb_call_info | 资产数量变化 | FAIL | 最近期资产数下降 66.7% |
| rq_cn_cb_call_info | 指标数量变化 | WARN | 最新期减少 1 个指标: call_amount |
| rq_cn_cb_call_info | 重复记录 | PASS | 无重复记录 |
| rq_cn_cb_put_info | 资产数量变化 | PASS | 资产数量稳定 (最新 1) |
| rq_cn_cb_put_info | 指标数量变化 | WARN | 最新期减少 1 个指标: put_amount, put_code |
| rq_cn_cb_put_info | 重复记录 | FAIL | 检测到 274 条重复记录 (99 组) |
| rq_cn_cb_credit_rating | 资产数量变化 | PASS | 资产数量稳定 (最新 2) |
| rq_cn_cb_credit_rating | 指标数量变化 | PASS | 指标数量稳定 (6 列) |
| rq_cn_cb_credit_rating | 重复记录 | FAIL | 检测到 4854 条重复记录 (1012 组) |
| rq_cn_cb_close_price_1d | 资产数量变化 | WARN | 最近期资产数轻微下降; 环比下降 5.3% |
| rq_cn_cb_close_price_1d | 指标数量变化 | PASS | 指标数量稳定 (3 列) |
| rq_cn_cb_close_price_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_cb_accrued_interest | 资产数量变化 | WARN | 最近期资产数轻微下降; 环比下降 3.6% |
| rq_cn_cb_accrued_interest | 指标数量变化 | WARN | 最新期减少 1 个指标: 110067.XSHG, 110070.XSHG, 110089.XSHG, 110094.XSHG, 111016.XSHG |
| rq_cn_cb_accrued_interest | 重复记录 | PASS | 无重复记录 |
| rq_cn_cb_cash_flow | 重复记录 | FAIL | 检测到 4671 条重复记录 (1018 组) |
| rq_cn_cb_coupon_rate | 重复记录 | FAIL | 检测到 6589 条重复记录 (1131 组) |
| rq_cn_cb_call_announcement | 资产数量变化 | FAIL | 最近期资产数下降 33.3% |
| rq_cn_cb_call_announcement | 指标数量变化 | PASS | 指标数量稳定或增加 (9 列) |
| rq_cn_cb_call_announcement | 重复记录 | FAIL | 检测到 1022 条重复记录 (263 组) |
| rq_cn_cb_std_discount | 资产数量变化 | PASS | 资产数量稳定 (最新 26) |
| rq_cn_cb_std_discount | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_cb_std_discount | 重复记录 | PASS | 无重复记录 |
| rq_cn_cb_industry | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_dominant | 资产数量变化 | PASS | 资产数量稳定 (最新 90) |
| rq_cn_fut_dominant | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_fut_dominant | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_dominant_quote_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 90) |
| rq_cn_fut_dominant_quote_1d | 指标数量变化 | PASS | 指标数量稳定 (16 列) |
| rq_cn_fut_dominant_quote_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_exchange_daily | 资产数量变化 | WARN | 最近期资产数轻微下降 |
| rq_cn_fut_exchange_daily | 指标数量变化 | PASS | 指标数量稳定 (10 列) |
| rq_cn_fut_exchange_daily | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_ex_factor | 重复记录 | FAIL | 检测到 5448 条重复记录 (96 组) |
| rq_cn_fut_roll_yield_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 86) |
| rq_cn_fut_roll_yield_1d | 指标数量变化 | PASS | 指标数量稳定 (7 列) |
| rq_cn_fut_roll_yield_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_warehouse | 资产数量变化 | PASS | 资产数量稳定 (最新 82) |
| rq_cn_fut_warehouse | 指标数量变化 | PASS | 指标数量稳定或增加 (8 列) |
| rq_cn_fut_warehouse | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_multiplier | 资产数量变化 | PASS | 资产数量稳定 (最新 91) |
| rq_cn_fut_multiplier | 指标数量变化 | PASS | 指标数量稳定 (4 列) |
| rq_cn_fut_multiplier | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_dividend_point | 资产数量变化 | PASS | 资产数量稳定 (最新 16) |
| rq_cn_fut_dividend_point | 指标数量变化 | PASS | 指标数量稳定 (2 列) |
| rq_cn_fut_dividend_point | 重复记录 | PASS | 无重复记录 |
| rq_cn_fut_commission_margin | 重复记录 | PASS | 无重复记录 |
| rq_cn_opt_quote_1d | 资产数量变化 | FAIL | 最近期资产数下降 6.4% |
| rq_cn_opt_quote_1d | 指标数量变化 | PASS | 指标数量稳定 (16 列) |
| rq_cn_opt_quote_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_opt_property | 资产数量变化 | WARN | 环比下降 22.2% |
| rq_cn_opt_property | 指标数量变化 | PASS | 指标数量稳定 (5 列) |
| rq_cn_opt_property | 重复记录 | FAIL | 检测到 1299050 条重复记录 (18970 组) |
| rq_cn_spot_quote_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 16) |
| rq_cn_spot_quote_1d | 指标数量变化 | PASS | 指标数量稳定 (13 列) |
| rq_cn_spot_quote_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_risk_factor_exposure_1d | 资产数量变化 | PASS | 资产数量稳定 (最新 5,201) |
| rq_cn_risk_factor_exposure_1d | 指标数量变化 | PASS | 指标数量稳定 (43 列) |
| rq_cn_risk_factor_exposure_1d | 重复记录 | PASS | 无重复记录 |
| rq_cn_macro_yield_curve | 指标数量变化 | PASS | 指标数量稳定 (17 列) |
| rq_cn_macro_shibor | 指标数量变化 | PASS | 指标数量稳定 (8 列) |

**通过: 174/274 | 警告: 34/274 | 失败: 66/274**

---

## 详情

### rq_cn_cs_instrument — [e] 重复记录

重复记录: 2 条 (0 组)

示例 (前 5 组):
| order_book_id | 重复次数 |
|---|------|

### rq_cn_etf_instrument — [e] 重复记录

重复记录: 2 条 (0 组)

示例 (前 5 组):
| order_book_id | 重复次数 |
|---|------|

### rq_cn_indx_instrument — [e] 重复记录

重复记录: 2 条 (0 组)

示例 (前 5 组):
| order_book_id | 重复次数 |
|---|------|

### rq_cn_cs_adj_factor — [c] 资产数量变化

| 期 | 20260520 | 20260521 | 20260522 | 20260525 | 20260526 |
|---|---|---|---|---|---|
| Latest | 37 | 55 | 62 | 35 | 73 |
| MOM | 1 | 9 | 4 | 8 | 5 |
| YOY | 39 | 36 | 53 | 56 | 56 |

### rq_cn_cs_adj_factor — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260520 | 4 | - | ex_end_date |
| 20260521 | 4 | +0 | ex_end_date |
| 20260522 | 5 | +1 | - |
| 20260525 | 4 | -1 | ex_end_date |
| 20260526 | 4 | +0 | ex_end_date |

### rq_cn_cs_performance — [c] 资产数量变化

| 期 | 20260424 | 20260425 | 20260428 | 20260430 | 20260507 |
|---|---|---|---|---|---|
| Latest | 1 | 5 | 6 | 5 | 1 |
| MOM | 2 | 2 | 4 | 3 | 1 |
| YOY | 2 | 1 | 1 | 1 | 1 |

### rq_cn_cs_forecast — [c] 资产数量变化

| 期 | 20260429 | 20260430 | 20260507 | 20260508 | 20260512 |
|---|---|---|---|---|---|
| Latest | 22 | 20 | 1 | 2 | 1 |
| MOM | 4 | 28 | 3 | 20 | 17 |
| YOY | 13 | 6 | 1 | 1 | 1 |

### rq_cn_cs_forecast — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260429 | 13 | - | forecast_eps_floor, forecast_eps_ceiling, net_profit_yoy_const_forecast |
| 20260430 | 13 | +0 | forecast_eps_floor, forecast_eps_ceiling, net_profit_yoy_const_forecast |
| 20260507 | 9 | -4 | forecast_np_floor, forecast_np_ceiling, forecast_eps_floor (+4) |
| 20260508 | 9 | +0 | forecast_earning_floor, forecast_earning_ceiling, forecast_eps_floor (+4) |
| 20260512 | 9 | +0 | forecast_earning_floor, forecast_earning_ceiling, forecast_eps_floor (+4) |

### rq_cn_cs_factor_valuation_1d — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260520 | 7 | - | - |
| 20260521 | 7 | +0 | - |
| 20260522 | 7 | +0 | - |
| 20260525 | 7 | +0 | - |
| 20260526 | 1 | -6 | pe_ratio_ttm, pb_ratio_lyr, ps_ratio_ttm (+3) |

### rq_cn_cs_factor_profitability_1d — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260520 | 6 | - | inc_net_profit_ttm, inc_total_revenue_annual, inc_net_profit_annual |
| 20260521 | 6 | +0 | inc_net_profit_ttm, inc_total_revenue_annual, inc_net_profit_annual |
| 20260522 | 6 | +0 | inc_net_profit_ttm, inc_total_revenue_annual, inc_net_profit_annual |
| 20260525 | 6 | +0 | inc_net_profit_ttm, inc_total_revenue_annual, inc_net_profit_annual |
| 20260526 | 1 | -5 | return_on_equity_ttm, return_on_asset_net_profit_ttm, net_profit_margin_ttm (+5) |

### rq_cn_cs_factor_technical_1d — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260520 | 9 | - | REVS5, REVS10, REVS20 (+4) |
| 20260521 | 9 | +0 | REVS5, REVS10, REVS20 (+4) |
| 20260522 | 9 | +0 | REVS5, REVS10, REVS20 (+4) |
| 20260525 | 9 | +0 | REVS5, REVS10, REVS20 (+4) |
| 20260526 | 1 | -8 | REVS5, REVS10, REVS20 (+12) |

### rq_cn_cs_shares_1d — [c] 资产数量变化

| 期 | 20260520 | 20260521 | 20260522 | 20260525 | 20260526 |
|---|---|---|---|---|---|
| Latest | 5,207 | 5,207 | 5,209 | 5,209 | 5,207 |
| MOM | 5,205 | 5,207 | 5,206 | 5,206 | 5,209 |
| YOY | 5,202 | 5,203 | 5,202 | 5,202 | 5,202 |

### rq_cn_cs_dividend — [c] 资产数量变化

| 期 | 20260518 | 20260519 | 20260520 | 20260610 | 20260709 |
|---|---|---|---|---|---|
| Latest | 25 | 24 | 4 | 1 | 1 |
| MOM | 4 | 1 | 1 | 23 | 1 |
| YOY | 19 | 19 | 39 | 52 | 57 |

### rq_cn_cs_dividend — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260518 | 8 | - | - |
| 20260519 | 8 | +0 | - |
| 20260520 | 8 | +0 | - |
| 20260610 | 7 | -1 | declaration_announcement_date |
| 20260709 | 7 | +0 | declaration_announcement_date |

### rq_cn_cs_suspended_1d — [c] 资产数量变化

| 期 | 20260520 | 20260521 | 20260522 | 20260525 | 20260526 |
|---|---|---|---|---|---|
| Latest | 19 | 16 | 16 | 16 | 16 |
| MOM | 14 | 11 | 11 | 14 | 15 |
| YOY | 22 | 26 | 29 | 29 | 29 |

### rq_cn_cs_industry — [e] 重复记录

重复记录: 10414 条 (5207 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 000001.SZ | 2 |
| 000002.SZ | 2 |
| 000004.SZ | 2 |
| 000006.SZ | 2 |
| 000007.SZ | 2 |

### rq_cn_indx_component — [c] 资产数量变化

| 期 | 20260227 | 20260331 | 20260430 | 20260508 | 20260512 |
|---|---|---|---|---|---|
| Latest | 28,275 | 28,393 | 28,604 | 5,255 | 28,670 |
| MOM | 28,117 | 28,275 | 28,393 | 28,393 | 28,393 |
| YOY | 5,186 | 5,193 | 5,197 | 5,197 | 5,197 |

### rq_cn_cs_incentive_plan — [c] 资产数量变化

| 期 | 20260523 | 20260525 | 20260526 | 20260527 | 20260528 |
|---|---|---|---|---|---|
| Latest | 6 | 3 | 4 | 2 | 3 |
| MOM | 63 | 57 | 57 | 28 | 89 |
| YOY | 15 | 21 | 9 | 17 | 17 |

### rq_cn_cs_buy_back — [c] 资产数量变化

| 期 | 20260520 | 20260521 | 20260522 | 20260523 | 20260526 |
|---|---|---|---|---|---|
| Latest | 2 | 1 | 4 | 6 | 6 |
| MOM | 2 | 12 | 14 | 34 | 30 |
| YOY | 5 | 5 | 3 | 2 | 7 |

### rq_cn_cs_private_placement — [c] 资产数量变化

| 期 | 20250723 | 20250816 | 20250822 | 20250903 | 20250923 |
|---|---|---|---|---|---|
| Latest | 1 | 2 | 1 | 1 | 1 |
| MOM | 1 | 1 | 1 | 1 | 1 |
| YOY | 1 | 1 | 1 | 1 | 2 |

### rq_cn_cs_restricted_shares — [c] 资产数量变化

| 期 | 20260520 | 20260521 | 20260522 | 20260523 | 20260526 |
|---|---|---|---|---|---|
| Latest | 8 | 3 | 4 | 6 | 3 |
| MOM | 1 | 8 | 4 | 3 | 4 |
| YOY | 4 | 10 | 4 | 6 | 2 |

### rq_cn_cs_leader_shares — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 43 | 31 | 33 | 33 | 5 |
| MOM | 9 | 9 | 11 | 16 | 23 |
| YOY | 35 | 39 | 27 | 37 | 26 |

### rq_cn_cs_main_shareholder — [c] 资产数量变化

| 期 | 20260520 | 20260521 | 20260522 | 20260523 | 20260526 |
|---|---|---|---|---|---|
| Latest | 2 | 3 | 1 | 2 | 2 |
| MOM | 29 | 256 | 227 | 489 | 602 |
| YOY | 5 | 5 | 2 | 5 | 3 |

### rq_cn_cs_holder_number — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 38 | 32 | 159 | 186 | 181 |
| MOM | 211 | 76 | 444 | 389 | 601 |
| YOY | 42 | 29 | 205 | 181 | 1 |

### rq_cn_cs_announcement — [c] 资产数量变化

| 期 | 20260522 | 20260523 | 20260524 | 20260525 | 20260526 |
|---|---|---|---|---|---|
| Latest | 1,169 | 761 | 11 | 421 | 563 |
| MOM | 935 | 1,076 | 1,247 | 1,060 | 16 |
| YOY | 1,054 | 1,042 | 672 | 8 | 437 |

### rq_cn_cs_staff_count — [c] 资产数量变化

| 期 | 20251205 | 20251211 | 20251212 | 20251218 | 20251225 |
|---|---|---|---|---|---|
| Latest | 2 | 3 | 1 | 1 | 1 |
| MOM | 1 | 1 | 1 | 1 | 2 |
| YOY | 2 | 1 | 1 | 1 | 2 |

### rq_cn_cs_block_trade — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 67 | 49 | 34 | 66 | 67 |
| MOM | 37 | 37 | 49 | 32 | 44 |
| YOY | 48 | 54 | 52 | 51 | 53 |

### rq_cn_cs_dividend_info — [c] 资产数量变化

| 期 | 20260116 | 20260317 | 20260331 | 20260410 | 20260415 |
|---|---|---|---|---|---|
| Latest | 1 | 1 | 8 | 1 | 1 |
| MOM | 1 | 1 | 1 | 1 | 1 |
| YOY | 1 | 1 | 13 | 13 | 1 |

### rq_cn_cs_dividend_info — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260116 | 8 | - | dividend_bonus_share, dividend_cash_before_tax, effective_date |
| 20260317 | 7 | -1 | ex_dividend_date, dividend_bonus_share, dividend_cash_before_tax (+1) |
| 20260331 | 7 | +0 | ex_dividend_date, dividend_bonus_share, dividend_transferred_share (+1) |
| 20260410 | 7 | +0 | ex_dividend_date, dividend_bonus_share, dividend_cash_before_tax (+1) |
| 20260415 | 7 | +0 | ex_dividend_date, dividend_bonus_share, dividend_cash_before_tax (+1) |

### rq_cn_cs_investor_ra — [c] 资产数量变化

| 期 | 20260521 | 20260522 | 20260523 | 20260524 | 20260525 |
|---|---|---|---|---|---|
| Latest | 146 | 171 | 5 | 11 | 83 |
| MOM | 73 | 54 | 80 | 98 | 8 |
| YOY | 209 | 159 | 171 | 13 | 7 |

### rq_cn_cs_vwap_1d — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 5,205 | 5,205 | 5,205 | 5,207 | 0 |
| MOM | 5,199 | 5,199 | 5,201 | 5,200 | 5,201 |
| YOY | 5,150 | 5,150 | 5,150 | 5,149 | 5,149 |

### rq_cn_cs_vwap_1d — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260519 | 3 | - | - |
| 20260520 | 3 | +0 | - |
| 20260521 | 3 | +0 | - |
| 20260522 | 3 | +0 | - |
| 20260525 | 2 | -1 | secu_code |

### rq_cn_cs_connect_holding — [c] 资产数量变化

| 期 | 20240812 | 20240813 | 20240814 | 20240815 | 20240816 |
|---|---|---|---|---|---|
| Latest | 3,341 | 3,341 | 3,341 | 3,338 | 3,337 |
| MOM | 3,344 | 3,344 | 3,344 | 3,344 | 3,344 |
| YOY | 3,127 | 3,127 | 3,127 | 3,126 | 3,126 |

### rq_cn_cs_special_treatment — [c] 资产数量变化

| 期 | 20260430 | 20260506 | 20260508 | 20260509 | 20260512 |
|---|---|---|---|---|---|
| Latest | 38 | 1 | 2 | 2 | 4 |
| MOM | 3 | 1 | 1 | 1 | 3 |
| YOY | 35 | 1 | 1 | 1 | 1 |

### rq_cn_cs_special_treatment — [e] 重复记录

重复记录: 7594 条 (1101 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 000003.SZ | 4 |
| 000004.SZ | 20 |
| 000005.SZ | 12 |
| 000007.SZ | 16 |
| 000008.SZ | 14 |

### rq_cn_cs_symbol_change — [c] 资产数量变化

| 期 | 20260430 | 20260508 | 20260509 | 20260511 | 20260512 |
|---|---|---|---|---|---|
| Latest | 37 | 1 | 2 | 2 | 4 |
| MOM | 4 | 2 | 2 | 3 | 3 |
| YOY | 34 | 1 | 1 | 1 | 1 |

### rq_cn_cs_symbol_change — [e] 重复记录

重复记录: 27154 条 (5526 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 000001.SZ | 8 |
| 000002.SZ | 8 |
| 000003.SZ | 6 |
| 000004.SZ | 32 |
| 000005.SZ | 20 |

### rq_cn_cs_basic_info — [e] 重复记录

重复记录: 11094 条 (5547 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 000001.SZ | 2 |
| 000002.SZ | 2 |
| 000003.SZ | 2 |
| 000004.SZ | 2 |
| 000005.SZ | 2 |

### rq_cn_cs_concept — [e] 重复记录

重复记录: 137450 条 (5148 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 000001.SZ | 42 |
| 000002.SZ | 50 |
| 000004.SZ | 28 |
| 000006.SZ | 8 |
| 000007.SZ | 10 |

### rq_cn_cs_industry_sws — [e] 重复记录

重复记录: 9156 条 (4578 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 000001.SZ | 2 |
| 000002.SZ | 2 |
| 000004.SZ | 2 |
| 000005.SZ | 2 |
| 000006.SZ | 2 |

### rq_cn_cs_industry_zx — [e] 重复记录

重复记录: 8384 条 (4192 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 000001.SZ | 2 |
| 000002.SZ | 2 |
| 000004.SZ | 2 |
| 000005.SZ | 2 |
| 000006.SZ | 2 |

### rq_cn_cs_audit_opinion — [e] 重复记录

重复记录: 18458 条 (9212 组)

示例 (前 5 组):
| secu_code | quarter | 重复次数 |
|---|---|------|
| 000001.SZ | 2024q4 | 2 |
| 000001.SZ | 2025q4 | 2 |
| 000002.SZ | 2024q4 | 2 |
| 000002.SZ | 2025q4 | 2 |
| 000004.SZ | 2024q4 | 2 |

### rq_cn_cs_dividend_amount — [e] 重复记录

重复记录: 4522 条 (1838 组)

示例 (前 5 组):
| secu_code | quarter | 重复次数 |
|---|---|------|
| 000001.SZ | 2025q2 | 2 |
| 000011.SZ | 2025q4 | 2 |
| 000034.SZ | 2025q4 | 2 |
| 000048.SZ | 2025q2 | 3 |
| 000058.SZ | 2025q4 | 2 |

### rq_cn_cs_forecast_date — [e] 重复记录

重复记录: 10406 条 (5203 组)

示例 (前 5 组):
| secu_code | quarter | 重复次数 |
|---|---|------|
| 000001.SZ | 2026q1 | 2 |
| 000002.SZ | 2026q1 | 2 |
| 000004.SZ | 2026q1 | 2 |
| 000006.SZ | 2026q1 | 2 |
| 000007.SZ | 2026q1 | 2 |

### rq_cn_cs_consensus_price — [c] 资产数量变化

| 期 | 20260521 | 20260522 | 20260523 | 20260524 | 20260525 |
|---|---|---|---|---|---|
| Latest | 141 | 176 | 188 | 530 | 336 |
| MOM | 329 | 430 | 423 | 505 | 429 |
| YOY | 307 | 194 | 178 | 236 | 822 |

### rq_cn_cs_consensus_indicator — [c] 资产数量变化

| 期 | 20260508 | 20260509 | 20260510 | 20260511 | 20260512 |
|---|---|---|---|---|---|
| Latest | 373 | 330 | 839 | 346 | 3 |
| MOM | 288 | 245 | 183 | 204 | 423 |
| YOY | 6 | 6 | 6 | 42 | 3 |

### rq_cn_cs_consensus_indicator — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260430 | 19 | - | net_profit_t1, net_profit_t2, revenue_t1 (+46) |
| 20260501 | 21 | +2 | net_profit_t1, net_profit_t2, revenue_t1 (+44) |
| 20260506 | 17 | -4 | net_profit_t1, net_profit_t2, revenue_t (+48) |
| 20260509 | 21 | +4 | net_profit_t2, revenue_t, revenue_t1 (+44) |
| 20260510 | 19 | -2 | net_profit_t1, net_profit_t2, revenue_t (+46) |

### rq_cn_cs_consensus_indicator — [e] 重复记录

重复记录: 160 条 (80 组)

示例 (前 5 组):
| secu_code | date | 重复次数 |
|---|---|------|
| 000001.SZ | 2026-04-12 00:00:00 | 2 |
| 000065.SZ | 2026-05-09 00:00:00 | 2 |
| 000338.SZ | 2026-03-30 00:00:00 | 2 |
| 000408.SZ | 2026-04-07 00:00:00 | 2 |
| 000425.SZ | 2026-05-10 00:00:00 | 2 |

### rq_cn_cs_abnormal — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 89 | 83 | 62 | 68 | 81 |
| MOM | 61 | 61 | 63 | 62 | 70 |
| YOY | 56 | 61 | 73 | 60 | 54 |

### rq_cn_cs_abnormal — [e] 重复记录

重复记录: 4965 条 (2303 组)

示例 (前 5 组):
| secu_code | date | 重复次数 |
|---|---|------|
| 000006.SZ | 2025-10-10 00:00:00 | 2 |
| 000010.SZ | 2025-07-14 00:00:00 | 2 |
| 000010.SZ | 2025-07-15 00:00:00 | 2 |
| 000014.SZ | 2025-09-23 00:00:00 | 2 |
| 000016.SZ | 2025-01-16 00:00:00 | 2 |

### rq_cn_cs_consensus_change — [c] 资产数量变化

| 期 | 20260410 | 20260417 | 20260424 | 20260430 | 20260508 |
|---|---|---|---|---|---|
| Latest | 1,131 | 1,294 | 1,348 | 2,841 | 1,380 |
| MOM | 2,841 | 1,328 | 1,312 | 2,835 | 1,131 |
| YOY | 2,896 | 2,890 | 2,908 | 2,896 | 2,903 |

### rq_cn_cs_consensus_momentum — [c] 资产数量变化

| 期 | 20260430 | 20260506 | 20260507 | 20260508 | 20260511 |
|---|---|---|---|---|---|
| Latest | 2,501 | 2,486 | 2,516 | 2,533 | 2,540 |
| MOM | 2,291 | 2,314 | 2,314 | 2,318 | 2,324 |
| YOY | - | - | - | - | - |

### rq_cn_cs_consensus_momentum — [e] 重复记录

重复记录: 232914 条 (116457 组)

示例 (前 5 组):
| secu_code | date | 重复次数 |
|---|---|------|
| 000001.SZ | 2026-02-09 00:00:00 | 2 |
| 000001.SZ | 2026-02-10 00:00:00 | 2 |
| 000001.SZ | 2026-02-11 00:00:00 | 2 |
| 000001.SZ | 2026-02-12 00:00:00 | 2 |
| 000001.SZ | 2026-02-13 00:00:00 | 2 |

### rq_cn_cs_consensus_exceed — [c] 资产数量变化

| 期 | 20260425 | 20260427 | 20260428 | 20260429 | 20260430 |
|---|---|---|---|---|---|
| Latest | 177 | 92 | 448 | 485 | 416 |
| MOM | 39 | 162 | 162 | 13 | 255 |
| YOY | 379 | 448 | 123 | 608 | 432 |

### rq_cn_cs_split — [c] 资产数量变化

| 期 | 20260521 | 20260522 | 20260525 | 20260526 | 20260527 |
|---|---|---|---|---|---|
| Latest | 7 | 8 | 7 | 12 | 9 |
| MOM | 2 | 2 | 2 | 1 | 1 |
| YOY | 5 | 6 | 6 | 6 | 11 |

### rq_cn_cs_industry_change — [e] 重复记录

重复记录: 23638 条 (5508 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 000001.SZ | 4 |
| 000002.SZ | 4 |
| 000003.SZ | 2 |
| 000004.SZ | 14 |
| 000005.SZ | 6 |

### rq_cn_cs_auction_1d — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 1,543 | 1,482 | 1,527 | 1,507 | 1,532 |
| MOM | 1,561 | 1,561 | 1,459 | 1,532 | 1,422 |
| YOY | 1,307 | 1,367 | 1,264 | 1,237 | 1,252 |

### rq_cn_cs_abnormal_detail — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 89 | 83 | 62 | 68 | 81 |
| MOM | 61 | 61 | 63 | 62 | 70 |
| YOY | 56 | 61 | 73 | 60 | 54 |

### rq_cn_indx_quote_1d — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 5,559 | 5,559 | 5,559 | 5,561 | 4,791 |
| MOM | 5,562 | 5,562 | 5,565 | 5,565 | 5,567 |
| YOY | 5,622 | 5,622 | 5,622 | 5,622 | 5,622 |

### rq_cn_indx_indicator — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260427 | 10 | - | - |
| 20260428 | 10 | +0 | - |
| 20260429 | 10 | +0 | - |
| 20260430 | 10 | +0 | - |
| 20260506 | 5 | -5 | pe_ttm, pe_lyr, pb_ttm (+2) |

### rq_cn_fund_nav — [c] 资产数量变化

| 期 | 20260428 | 20260429 | 20260430 | 20260506 | 20260507 |
|---|---|---|---|---|---|
| Latest | 1,296 | 1,295 | 1,329 | 1,295 | 1,262 |
| MOM | 208 | 1,298 | 1,331 | 208 | 1,295 |
| YOY | 1,301 | 1,301 | 1,331 | 1,301 | 1,300 |

### rq_cn_fund_nav — [e] 重复记录

重复记录: 4024265 条 (1696 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 000001 | 5936 |
| 000003 | 3181 |
| 000004 | 3181 |
| 000005 | 3211 |
| 000006 | 1733 |

### rq_cn_cb_quote_1d — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 334 | 334 | 334 | 334 | 334 |
| MOM | 345 | 345 | 345 | 344 | 341 |
| YOY | 479 | 479 | 478 | 476 | 476 |

### rq_cn_cb_indicators_1d — [c] 资产数量变化

| 期 | 20260429 | 20260430 | 20260506 | 20260507 | 20260508 |
|---|---|---|---|---|---|
| Latest | 337 | 337 | 336 | 337 | 336 |
| MOM | 358 | 355 | 351 | 351 | 349 |
| YOY | 477 | 478 | 478 | 478 | 478 |

### rq_cn_cb_conversion_price — [e] 重复记录

重复记录: 5618 条 (1040 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 100009.SH | 2 |
| 100016.SH | 7 |
| 100087.SH | 6 |
| 100096.SH | 4 |
| 100117.SH | 2 |

### rq_cn_cb_conversion_info — [c] 资产数量变化

| 期 | 20260425 | 20260427 | 20260428 | 20260429 | 20260430 |
|---|---|---|---|---|---|
| Latest | 2 | 46 | 40 | 52 | 34 |
| MOM | 39 | 2 | 2 | 33 | 18 |
| YOY | 32 | 1 | 25 | 28 | 27 |

### rq_cn_cb_conversion_info — [e] 重复记录

重复记录: 106260 条 (1054 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 100001.SH | 189 |
| 100009.SH | 548 |
| 100016.SH | 376 |
| 100087.SH | 141 |
| 100096.SH | 300 |

### rq_cn_cb_call_info — [c] 资产数量变化

| 期 | 20260414 | 20260415 | 20260417 | 20260421 | 20260424 |
|---|---|---|---|---|---|
| Latest | 3 | 1 | 1 | 3 | 2 |
| MOM | 1 | 2 | 2 | 1 | 1 |
| YOY | 1 | 1 | 1 | 1 | 1 |

### rq_cn_cb_call_info — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260414 | 7 | - | - |
| 20260415 | 6 | -1 | call_amount |
| 20260417 | 6 | +0 | call_amount |
| 20260421 | 6 | +0 | call_amount |
| 20260424 | 6 | +0 | call_amount |

### rq_cn_cb_put_info — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260402 | 8 | - | put_code |
| 20260409 | 8 | +0 | put_code |
| 20260421 | 7 | -1 | put_amount, put_code |
| 20260422 | 7 | +0 | put_amount, put_code |
| 20260428 | 7 | +0 | put_amount, put_code |

### rq_cn_cb_put_info — [e] 重复记录

重复记录: 274 条 (99 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 110009.SH | 5 |
| 110030.SH | 2 |
| 110031.SH | 3 |
| 110045.SH | 2 |
| 110047.SH | 2 |

### rq_cn_cb_credit_rating — [e] 重复记录

重复记录: 4854 条 (1012 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 100016.SH | 2 |
| 100117.SH | 3 |
| 100236.SH | 3 |
| 100795.SH | 3 |
| 110001.SH | 3 |

### rq_cn_cb_close_price_1d — [c] 资产数量变化

| 期 | 20260424 | 20260427 | 20260428 | 20260429 | 20260430 |
|---|---|---|---|---|---|
| Latest | 339 | 339 | 338 | 337 | 337 |
| MOM | 358 | 358 | 358 | 358 | 355 |
| YOY | - | - | - | - | - |

### rq_cn_cb_accrued_interest — [c] 资产数量变化

| 期 | 20260504 | 20260505 | 20260506 | 20260507 | 20260508 |
|---|---|---|---|---|---|
| Latest | 345 | 345 | 345 | 345 | 344 |
| MOM | 358 | 358 | 358 | 358 | 356 |
| YOY | - | - | - | - | - |

### rq_cn_cb_accrued_interest — [d] 指标数量变化

| 日期 | 非空列数 | 变化 | 空列 |
|------|---------|------|------|
| 20260504 | 346 | - | 110067.XSHG, 110070.XSHG, 110089.XSHG (+48) |
| 20260505 | 346 | +0 | 110067.XSHG, 110070.XSHG, 110089.XSHG (+48) |
| 20260506 | 346 | +0 | 110067.XSHG, 110070.XSHG, 110089.XSHG (+48) |
| 20260507 | 346 | +0 | 110067.XSHG, 110070.XSHG, 110089.XSHG (+48) |
| 20260508 | 345 | -1 | 110067.XSHG, 110070.XSHG, 110089.XSHG (+49) |

### rq_cn_cb_cash_flow — [e] 重复记录

重复记录: 4671 条 (1018 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 100001.SH | 3 |
| 100009.SH | 5 |
| 100016.SH | 5 |
| 100087.SH | 5 |
| 100096.SH | 3 |

### rq_cn_cb_coupon_rate — [e] 重复记录

重复记录: 6589 条 (1131 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 100001.SH | 5 |
| 100009.SH | 5 |
| 100016.SH | 5 |
| 100087.SH | 5 |
| 100096.SH | 3 |

### rq_cn_cb_call_announcement — [c] 资产数量变化

| 期 | 20260429 | 20260430 | 20260506 | 20260507 | 20260508 |
|---|---|---|---|---|---|
| Latest | 2 | 3 | 2 | 3 | 3 |
| MOM | 1 | 1 | 1 | 1 | 1 |
| YOY | 1 | 1 | 2 | 2 | 2 |

### rq_cn_cb_call_announcement — [e] 重复记录

重复记录: 1022 条 (263 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 100236.SH | 2 |
| 110044.SH | 9 |
| 110048.SH | 8 |
| 110052.SH | 5 |
| 110055.SH | 9 |

### rq_cn_fut_exchange_daily — [c] 资产数量变化

| 期 | 20260424 | 20260427 | 20260428 | 20260429 | 20260430 |
|---|---|---|---|---|---|
| Latest | 870 | 870 | 869 | 869 | 869 |
| MOM | 867 | 867 | 867 | 867 | 868 |
| YOY | - | - | - | - | - |

### rq_cn_fut_ex_factor — [e] 重复记录

重复记录: 5448 条 (96 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| A | 85 |
| AD | 8 |
| AG | 43 |
| AL | 295 |
| AO | 22 |

### rq_cn_opt_quote_1d — [c] 资产数量变化

| 期 | 20260519 | 20260520 | 20260521 | 20260522 | 20260525 |
|---|---|---|---|---|---|
| Latest | 26,715 | 26,748 | 27,157 | 27,234 | 25,502 |
| MOM | 27,567 | 27,567 | 27,804 | 28,139 | 28,320 |
| YOY | 17,580 | 17,629 | 18,046 | 17,404 | 17,597 |

### rq_cn_opt_property — [c] 资产数量变化

| 期 | 20260424 | 20260427 | 20260428 | 20260429 | 20260430 |
|---|---|---|---|---|---|
| Latest | 1,092 | 1,094 | 1,102 | 1,104 | 1,104 |
| MOM | 1,404 | 1,036 | 1,036 | 1,036 | 1,036 |
| YOY | 1,074 | 1,076 | 1,076 | 1,076 | 1,076 |

### rq_cn_opt_property — [e] 重复记录

重复记录: 1299050 条 (18970 组)

示例 (前 5 组):
| secu_code | 重复次数 |
|---|------|
| 10000001 | 28 |
| 10000002 | 28 |
| 10000003 | 28 |
| 10000004 | 28 |
| 10000005 | 28 |


---

## 执行补充

- registry ricequant 可检查目录: 113 个
- 不适用/跳过检查: 65 项
- 执行异常检查: 0 项