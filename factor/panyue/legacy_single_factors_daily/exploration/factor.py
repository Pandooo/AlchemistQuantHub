"""AQH reconstruction of logs/code/SINGLE_FACTORS_DAILY.py.

This research factor pool preserves every maintained legacy factor output.
Formula-compatible factors compute from AQH matrix dependencies. Factors whose
data source or semantic mapping is not yet exact are still registered as
BaseFactor placeholders and return NaN, so they do not block runnable factors.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, PostProcess


_M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close_adj"
_M_CLOSE_RAW = "ricequant_cn_eq_stock_quote_1d_close"
_M_OPEN = "ricequant_cn_eq_stock_quote_1d_open_adj"
_M_HIGH = "ricequant_cn_eq_stock_quote_1d_high_adj"
_M_LOW = "ricequant_cn_eq_stock_quote_1d_low_adj"
_M_LIMIT_UP = "ricequant_cn_eq_stock_quote_1d_limit_up"
_M_LIMIT_DOWN = "ricequant_cn_eq_stock_quote_1d_limit_down"
_M_VOLUME = "ricequant_cn_eq_stock_quote_1d_volume"
_M_AMOUNT = "ricequant_cn_eq_stock_quote_1d_total_turnover"
_M_TURNOVER = "ricequant_cn_eq_stock_turnover_1d_today"
_M_ALL_MARKET_MEMBER = "ricequant_cn_eq_stock_universe_1d_all_market_member"
_M_MARKET_CAP = "ricequant_cn_eq_stock_valuation_1d_market_cap"
_M_PE = "wind_cn_eq_stock_valinfo_1d_s_val_pe_ttm"
_M_PE_PB_ROE2 = "ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm"
_M_PB = "ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr"
_M_SHARES_TOTAL = "ricequant_cn_eq_stock_shares_1d_total"
_M_SHARES_CIRCULATION_A = "ricequant_cn_eq_stock_shares_1d_circulation_a"
_M_DIVIDEND_YIELD = "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm"
_M_OPERATING_REVENUE_TTM = "ricequant_cn_eq_stock_fin_is_ttm_operating_revenue"
_M_FIN_IS_ALL_OPERATING_REVENUE = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"
_M_FIN_IS_ALL_OPERATING_REVENUE_TTM = "ricequant_cn_eq_stock_fin_is_all_operating_revenueTTM"
_M_FIN_IS_ALL_ADJUSTED_NET_PROFIT = "ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit"
_M_FIN_IS_ALL_NET_PROFIT = "ricequant_cn_eq_stock_fin_is_all_net_profit"
_M_FIN_IS_ALL_NET_PROFIT_PARENT = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
_M_FIN_IS_ALL_NET_PROFIT_TTM = "ricequant_cn_eq_stock_fin_is_all_net_profitTTM"
_M_FIN_IS_ALL_NP_PARENT_TTM = "ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM"
_M_FIN_IS_ALL_NET_PROFIT_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl"
_M_FIN_IS_ALL_GROSS_PROFIT = "ricequant_cn_eq_stock_fin_is_all_gross_profit"
_M_FIN_IS_ALL_NON_RECURRING_PNL = "ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl"
_M_FIN_IS_ALL_PROFIT_FROM_OPERATION = "ricequant_cn_eq_stock_fin_is_all_profit_from_operation"
_M_FIN_IS_ALL_INCOME_TAX = "ricequant_cn_eq_stock_fin_is_all_income_tax"
_M_FIN_IS_ALL_FINANCING_EXPENSE = "ricequant_cn_eq_stock_fin_is_all_financing_expense"
_M_FIN_IS_ALL_COST_OF_GOODS_SOLD = "ricequant_cn_eq_stock_fin_is_all_cost_of_goods_sold"
_M_FIN_IS_ALL_BASIC_EPS = "ricequant_cn_eq_stock_fin_is_all_basic_earnings_per_share"
_M_FIN_BS_ALL_ADVANCE_FROM_CUSTOMERS = "ricequant_cn_eq_stock_fin_bs_all_advance_from_customers"
_M_FIN_BS_ALL_CONTRACT_LIABILITIES = "ricequant_cn_eq_stock_fin_bs_all_contract_liabilities"
_M_FIN_BS_ALL_ACCTS_PAYABLE = "ricequant_cn_eq_stock_fin_bs_all_accts_payable"
_M_FIN_BS_ALL_BOND_PAYABLE = "ricequant_cn_eq_stock_fin_bs_all_bond_payable"
_M_FIN_BS_ALL_CASH_EQUIVALENT = "ricequant_cn_eq_stock_fin_bs_all_cash_equivalent"
_M_FIN_BS_ALL_CONSTRUCTION_IN_PROGRESS = "ricequant_cn_eq_stock_fin_bs_all_construction_in_progress"
_M_FIN_BS_ALL_EQUITY_PARENT = "ricequant_cn_eq_stock_fin_bs_all_equity_parent_company"
_M_FIN_BS_ALL_FINANCIAL_LIABILITIES = "ricequant_cn_eq_stock_fin_bs_all_financial_liabilities"
_M_FIN_BS_ALL_INVENTORY = "ricequant_cn_eq_stock_fin_bs_all_inventory"
_M_FIN_BS_ALL_LIABILITIES_HOLD_FOR_SALE = "ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale"
_M_FIN_BS_ALL_LONG_TERM_LOANS = "ricequant_cn_eq_stock_fin_bs_all_long_term_loans"
_M_FIN_BS_ALL_LONG_TERM_PAYABLE = "ricequant_cn_eq_stock_fin_bs_all_long_term_payable"
_M_FIN_BS_ALL_BILL_ACCTS_RECEIVABLE = "ricequant_cn_eq_stock_fin_bs_all_bill_accts_receivable"
_M_FIN_BS_ALL_BILL_RECEIVABLE = "ricequant_cn_eq_stock_fin_bs_all_bill_receivable"
_M_FIN_BS_ALL_NET_ACCTS_RECEIVABLE = "ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable"
_M_FIN_BS_ALL_NET_FIXED_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_net_fixed_assets"
_M_FIN_BS_ALL_NON_CURRENT_LIABILITY_DUE_ONE_YEAR = "ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year"
_M_FIN_BS_ALL_PREPAYMENT = "ricequant_cn_eq_stock_fin_bs_all_prepayment"
_M_FIN_BS_ALL_SHORT_TERM_DEBT = "ricequant_cn_eq_stock_fin_bs_all_short_term_debt"
_M_FIN_BS_ALL_SHORT_TERM_LOANS = "ricequant_cn_eq_stock_fin_bs_all_short_term_loans"
_M_FIN_BS_ALL_TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
_M_FIN_BS_ALL_TOTAL_EQUITY = "ricequant_cn_eq_stock_fin_bs_all_total_equity"
_M_FIN_BS_ALL_TOTAL_LIABILITIES = "ricequant_cn_eq_stock_fin_bs_all_total_liabilities"
_M_FIN_CF_ALL_CFO = "ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating_activities"
_M_FIN_DIVIDEND_TTM0 = "ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0"
_M_FIN_NP_PARENT_TTM0 = "ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0"
_M_FIN_NP_PARENT_MRQ0 = "ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_mrq_0"
_M_FIN_OR_MRQ0 = "ricequant_cn_eq_stock_financial_1d_operating_revenue_mrq_0"
_M_FIN_ROIC_Q = "ricequant_cn_eq_stock_financial_1d_return_on_invested_capital"
_M_FIN_ROIC_TTM = "ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_ttm"
_M_PROFIT_NPM_TTM = "ricequant_cn_eq_stock_profitability_1d_net_profit_margin_ttm"
_M_PROFIT_INC_NET_PROFIT_TTM = "ricequant_cn_eq_stock_profitability_1d_net_profit_growth_ratio_ttm"
_M_PROFIT_INC_REVENUE_TTM = "ricequant_cn_eq_stock_profitability_1d_inc_revenue_ttm"
_M_HOLDER_NUMBER = "ricequant_cn_eq_stock_holder_number_a_share_holders"
_M_CONSENSUS_NP_ROLL = "gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll"
_M_CONSENSUS_BY_YEAR_OR_YOY = "gogoal_cn_eq_stock_consensus_by_year_con_or_yoy"
_M_CONSENSUS_BY_YEAR_NP_YOY = "gogoal_cn_eq_stock_consensus_by_year_con_np_yoy"
_M_CONSENSUS_BY_YEAR_NP_TYPE = "gogoal_cn_eq_stock_consensus_by_year_con_np_type"
_M_REPORT_FORECAST_NP = "gogoal_cn_eq_stock_report_forecast_by_year_forecast_np"
_M_TEMP_NP_ADJUST = "temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate"
_M_TEMP_UEPERC = "temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise"
_M_INDUSTRY_SW1 = "ricequant_cn_eq_stock_industry_sw1_firstindustrycode"
_M_RQ_INDEX_CLOSE = "ricequant_cn_indx_quote_1d_close"
_M_QFII_HOLDINGS = "gild_cn_eq_stock_holding_stat_qfiiholdings"
_M_QFII_HOLDINGS_LEGACY = "gild_cn_eq_stock_holding_stat_legacy_reportdate_qfiiholdings"
_M_FUND_MKTCAP_CHG = "temp_gild_cn_fund_portfolio_q_top10_holding_mktcap_chg"
_M_WIND_INDEX_CLOSE = "wind_cn_eq_index_1d_s_dq_close"
_M_WIND_INDEX_OPEN = "wind_cn_eq_index_mktinfo_1d_s_dq_open"
_M_WIND_INDEX_PRECLOSE = "wind_cn_eq_index_mktinfo_1d_s_dq_preclose"
_M_WIND_AOG_INCOME_EVENT = "wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event"
_M_WIND_AOG_PROFITEXPRESS_EVENT = "wind_cn_eq_stock_profitexpress_ann_event"
_M_WIND_AOG_PROFITNOTICE_EVENT = "wind_cn_eq_stock_profitnotice_firstann_event"
_M_WIND_VALINFO_S_VAL_MV = "wind_cn_eq_stock_valinfo_1d_s_val_mv"
_M_WIND_VALINFO_TOT_SHR_TODAY = "wind_cn_eq_stock_valinfo_1d_tot_shr_today"
_M_WIND_VALINFO_S_PRICE_DIV_DPS = "wind_cn_eq_stock_valinfo_1d_s_price_div_dps"
_M_WIND_VALINFO_NET_PROFIT_PARENT_COMP_TTM = "wind_cn_eq_stock_valinfo_1d_net_profit_parent_comp_ttm"
_M_WIND_VALINFO_NET_INCR_CASH_CASH_EQU_TTM = "wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm"
_M_WIND_CONS_ROLL_NET_PROFIT_YOY = "wind_cn_eq_stock_consensus_net_profit_yoy_180d"
_M_WIND_CONS_ROLL_NET_PROFIT_YOY2 = "wind_cn_eq_stock_consensus_net_profit_yoy2_180d"
_M_WIND_CONS_ROLL_OPER_REVENUE_YOY = "wind_cn_eq_stock_consensus_oper_revenue_yoy_180d"
_M_WIND_CONS_ROLL_OPER_REVENUE_YOY2 = "wind_cn_eq_stock_consensus_oper_revenue_yoy2_180d"
_M_LEGACY_STATIC_INDUSTRY_SW1 = "temp_ricequant_cn_eq_stock_industry_1d_sw1_static_firstindustrycode"

_LEGACY_TURN5D_RANK_HISTORY_START = "2005-01-04"
_LEGACY_TURN5D_RANK_HISTORY_WINDOW = 252


_LEGACY_POST_PROCESSING = (
    PostProcess("non_neutralized", "mad_zscore", {}, index=10),
    PostProcess(
        "market_neutralized",
        "neutralize",
        {
            "field": _M_MARKET_CAP,
            "method": "ols_residual",
            "standardize_field": "mad_zscore",
            "fit_intercept": False,
            "min_count": 2,
            "source": "non_neutralized",
        },
        index=20,
    ),
    PostProcess(
        "market_industry_neutralized",
        "industry_group_zscore",
        {"field": _M_LEGACY_STATIC_INDUSTRY_SW1, "source": "market_neutralized", "ddof": 1},
        index=30,
    ),
    PostProcess(
        "pct_nn",
        "standardize",
        {"method": "rank_pct", "source": "non_neutralized"},
        index=40,
    ),
    PostProcess(
        "pct",
        "standardize",
        {"method": "rank_pct", "source": "market_industry_neutralized"},
        index=50,
    ),
    PostProcess(
        "final_neutralized",
        "identity",
        {"source": "market_industry_neutralized"},
        index=60,
    ),
)

_LEGACY_MKT_CAP_POST_PROCESSING = (
    PostProcess("non_neutralized", "mad_zscore", {}, index=10),
    PostProcess(
        "industry_group_zscore",
        "industry_group_zscore",
        {"field": _M_LEGACY_STATIC_INDUSTRY_SW1, "source": "non_neutralized"},
        index=20,
    ),
    PostProcess(
        "market_industry_neutralized",
        "standardize",
        {"method": "zscore", "source": "industry_group_zscore"},
        index=30,
    ),
    PostProcess(
        "pct_nn",
        "standardize",
        {"method": "rank_pct", "source": "non_neutralized"},
        index=40,
    ),
    PostProcess(
        "pct",
        "standardize",
        {"method": "rank_pct", "source": "market_industry_neutralized"},
        index=50,
    ),
    PostProcess(
        "final_neutralized",
        "identity",
        {"source": "market_industry_neutralized"},
        index=60,
    ),
)

_DERIVATIVE_SUFFIXES = (
    "",
    "_YOY",
    "_DELTA",
    "_QOQ",
    "_DELTA_Q",
    "_YOY_DELTA_Q",
    "_YOY_QOQ",
)

_STYLE_MAP = {
    "PROFIT": "profit",
    "GROWTH": "growth",
    "VALUE": "value",
    "VOL": "volatility",
    "LIQUIDITY": "liquidity",
    "REVERSE": "reversal",
    "MOMENTUM": "momentum",
    "PEAD": "sentiment",
    "SCALE": "size",
}

_A_NEEDS_DATA_REASON = "已裁决 A 方案, 但严格复现所需 raw/matrix 尚未完成数据施工"
_S_NEEDS_ANCHOR_REASON = "已裁决 S 审计方案: 因子名/描述与旧实现冲突时以旧代码事实源为准, 待旧输出锚点确认"

_METHODS = """
PROFIT|ROE_Q|ROE_Q|derivative|823|单季度净资产收益率|单季度净资产收益率
PROFIT|ROE_TTM|ROE_TTM|derivative|838|TTM净资产收益率|TTM净资产收益率
PROFIT|ROE_LOG_OLS_RESID|ROE_LOG_OLS_RESID|single|853|ROE单季度自然对数回归残差(OLS)|TTM扣非归母净利润(对数)对所有者权益(对数)回归取残差
PROFIT|ROA_Q|ROA_Q|derivative|885|单季度总资产收益率|单季度总资产收益率
PROFIT|ROA_TTM|ROA_TTM|derivative|900|TTM总资产收益率|TTM总资产收益率
PROFIT|ROIC_Q|ROIC_Q|derivative|915|单季度投资资本回报率|单季度投资资本回报率
PROFIT|ROIC_TTM|ROIC_TTM|derivative|930|TTM投资资本回报率|TTM投资资本回报率
PROFIT|GPM_Q|GPM_Q|derivative|945|单季度毛利率|单季度毛利率
PROFIT|GPM_TTM|GPM_TTM|derivative|960|TTM毛利率|TTM毛利率
PROFIT|NPM_Q|NPM_Q|derivative|975|单季度扣非归母净利率|单季度扣非归母净利率
PROFIT|NPM_TTM|NPM_TTM|derivative|990|TTM扣非归母净利率|TTM扣非归母净利率
PROFIT|OP_TTM|OP_TTM|derivative|1005|TTM营业收入|TTM营业收入
PROFIT|OP_YTD|OP_YTD|derivative|1020|YTD营业收入|YTD营业收入
PROFIT|OP_Q|OP_Q|derivative|1035|单季度营业收入|单季度营业收入
PROFIT|NP_Q|NP_Q|derivative|1050|单季度扣非归母净利润|单季度扣非归母净利润
PROFIT|NP_YTD|NP_YTD|derivative|1087|YTD扣非归母净利润|YTD扣非归母净利润
PROFIT|NP_TTM|NP_TTM|derivative|1101|TTM扣非归母净利润|TTM扣非归母净利润
PROFIT|NET_CASH_Q|NET_CASH_Q|derivative|1115|单季度经营性净现金流|单季度经营性净现金流
PROFIT|NET_CASH_YTD|NET_CASH_YTD|derivative|1129|YTD经营性净现金流|YTD经营性净现金流
PROFIT|NET_CASH_TTM|NET_CASH_TTM|derivative|1143|TTM经营性净现金流|TTM经营性净现金流
PROFIT|ROE_RANK_STB_3Y|ROE_RANK_STB_3Y|single|1157|TTM净资产收益率三年分位稳定性|TTM净资产收益率在过去三年分位的均值/标准差
PROFIT|REAL_INVENTOR_TTM|REAL_INVENTOR_TTM|single|1188|真实库存占比TTM|真实库存占比 = (存货 - 预收账款 - 合同负债) / 总资产, 分子TTM, 分母TTM
PROFIT|REAL_INVENTOR|REAL_INVENTOR|single|1212|真实库存占比|真实库存占比 = (存货 - 预收账款 - 合同负债) / 总资产
PROFIT|TAKEUP|TAKEUP|single|1236|占用资金占总资产比例TTM|占用资金占总资产比例 = (应付账款 + 预收账款 - 应收账款 - 预付账款) / 总资产, 分子TTM, 分母TTM
PROFIT|ADVOOPER|ADVOOPER|single|1258|预收账款占比TTM|预收账款占比 = (预收账款 + 合同负债) / 营业收入, 分子TTM, 分母TTM
PROFIT|CASH_EQUI|CASH_EQUI|single|1281|类现金资产占比TTM|类现金资产/总资产, 分子TTM, 分母TTM
PROFIT|IDOA|IDOA|single|1303|带息负债占比TTM|带息负债占总资产比例 = 带息负债/总资产, 分子TTM, 分母TTM
PROFIT|INV|INV|single|1325|存货占比TTM|存货/总资产, 分子TTM, 分母TTM
PROFIT|FIX_CONST_IN_PROG|FIX_CONST_IN_PROG|single|1349|固定资产+在建工程占比TTM|（固定资产 + 在建工程）/总资产, 分子TTM, 分母TTM
PROFIT|CASH_OF_NP_TTM|CASH_OF_NP_TTM|single|1373|净利润现金含量TTM|经营性活动现金流净额 / 净利润, 分子TTM, 分母TTM
GROWTH|NP2_Q_YOY|NP2_Q_YOY|single|1448|单季度净利润同比增速|单季度净利润同比增速
GROWTH|NP_Q_YOY_QOQ2|NP_Q_YOY_QOQ2|single|1473|单季度扣非归母净利润同比增速环比增速(仅使用年报)|单季度扣非归母净利润同比增速环比增速
GROWTH|NP_Q_YOY_QOQ3|NP_Q_YOY_QOQ3|single|1503|单季度扣非归母净利润同比增速环比增速(仅使用一季报)|单季度扣非归母净利润同比增速环比增速
GROWTH|SUE|SUE|single|1531|标准化预期外盈利|当期单季度归母净利润相对历史预期差
GROWTH|SUE_2ND|SUE_2ND|single|1577|标准化预期外盈利加速|SUE 加速
GROWTH|SUR|SUR|single|1609|标准化预期外营收|标准化预期外营收
GROWTH|UEPERC|UEPERC|single|1641|单季净利润超预期幅度|分析师全年预期拆分季度后与公告季度净利润比较
GROWTH|FORECAST_OP_YOY_FY1|FORECAST_OP_YOY_FY1|single|1733|本年度一致预期营收同比增速|朝阳永续 FY1 一致预期营收同比
GROWTH|FORECAST_NP_YOY_FY1|FORECAST_NP_YOY_FY1|single|1784|本年度一致预期净利润同比增速|朝阳永续 FY1 一致预期净利润同比
GROWTH|FORECAST_OP_YOY_FY2|FORECAST_OP_YOY_FY2|single|1836|下一年度一致预期营收同比增速|朝阳永续 FY2 一致预期营收同比
GROWTH|FORECAST_NP_YOY_FY2|FORECAST_NP_YOY_FY2|single|1888|下一年度一致预期净利润同比增速|朝阳永续 FY2 一致预期净利润同比
GROWTH|FORECAST_OP_YOY_FY1_WIND|FORECAST_OP_YOY_FY1_WIND|single|1939|本年度一致预期营收同比增速(Wind)|Wind 一致预期 FY1 营收同比
GROWTH|FORECAST_OP_YOY_FY2_WIND|FORECAST_OP_YOY_FY2_WIND|single|1979|下一年度一致预期营收同比增速(Wind)|Wind 一致预期 FY2 营收同比
GROWTH|FORECAST_NP_YOY_FY1_WIND|FORECAST_NP_YOY_FY1_WIND|single|2019|本年度一致预期净利润同比增速(Wind)|Wind 一致预期 FY1 净利润同比
GROWTH|FORECAST_NP_YOY_FY2_WIND|FORECAST_NP_YOY_FY2_WIND|single|2059|下一年度一致预期净利润同比增速(Wind)|Wind 一致预期 FY2 净利润同比
GROWTH|ROE_PROTECTOR|ROE_PROTECTOR|single|2099|G-ROE(1-D)|G-ROE(1-D)
GROWTH|OP_Q_YOY_STB_2Y|OP_Q_YOY_STB_2Y|single|2166|单季度营收增速两年稳定性|单季度营收增速当期值/过去8个季度标准差
GROWTH|OP_TTM_YOY_STB_2Y|OP_TTM_YOY_STB_2Y|single|2194|TTM营收增速两年稳定性|TTM营收增速当期值/过去8个季度标准差
GROWTH|NP_Q_YOY_STB_2Y|NP_Q_YOY_STB_2Y|single|2222|单季度扣非归母净利润增速两年稳定性|单季度净利润增速当期值/过去8个季度标准差
GROWTH|NP_TTM_YOY_STB_2Y|NP_TTM_YOY_STB_2Y|single|2250|TTM扣非归母净利润增速两年稳定性|TTM净利润增速当期值/过去8个季度标准差
GROWTH|EPS_ACCELERATION|EPS_ACCELERATION|single|2278|EPS加速|经过去8期EPS标准差调整后单季度EPS同比增速的环比增速
GROWTH|EPS_ACCELERATION2|EPS_ACCELERATION2|single|2316|EPS加速(使用一季报)|EPS 加速，一季报口径
GROWTH|EPS_ACCELERATION3|EPS_ACCELERATION3|single|2351|EPS加速(使用年报和一季报)|EPS 加速，年报和一季报口径
GROWTH|EPS_TTM_ACCELERATION|EPS_TTM_ACCELERATION|single|2384|EPS加速(TTM)|TTM EPS 同比增速环比
GROWTH|EPS_TTM_ACCELERATION2|EPS_TTM_ACCELERATION2|single|2435|EPS加速(TTM，使用一季报)|TTM EPS 加速，一季报口径
GROWTH|EPS_TTM_ACCELERATION3|EPS_TTM_ACCELERATION3|single|2485|EPS加速(TTM，使用年报和一季报)|TTM EPS 加速，年报和一季报口径
GROWTH|NP_TTM_ACCELERATION|NP_TTM_ACCELERATION|single|2533|TTM扣非归母净利润加速度|TTM扣非归母净利润同比增速环比变化
GROWTH|NP_TTM_ACCELERATION2|NP_TTM_ACCELERATION2|single|2560|TTM扣非归母净利润加速度(仅使用年报)|TTM扣非归母净利润加速度年报口径
GROWTH|NP_TTM_ACCELERATION3|NP_TTM_ACCELERATION3|single|2589|TTM扣非归母净利润加速度(仅使用一季报)|TTM扣非归母净利润加速度一季报口径
GROWTH|OP_TTM_ACCELERATION|OP_TTM_ACCELERATION|single|2615|TTM营业收入同比增速加速度|TTM营业收入同比增速加速度
GROWTH|OP_TTM_ACCELERATION2|OP_TTM_ACCELERATION2|single|2641|TTM营业收入同比增速加速度(仅使用年报)|TTM营业收入加速度年报口径
GROWTH|OP_TTM_ACCELERATION3|OP_TTM_ACCELERATION3|single|2669|TTM营业收入同比增速加速度(仅使用一季报)|TTM营业收入加速度一季报口径
GROWTH|NP_Q_STDADJ_ACCELERATION|NP_Q_STDADJ_ACCELERATION|single|2698|单季度扣非归母净利润标准差调整加速度|单季度扣非净利润标准差调整加速度
GROWTH|NP_TTM_STDADJ_ACCELERATION|NP_TTM_STDADJ_ACCELERATION|single|2738|TTM扣非归母净利润标准差调整加速度|TTM扣非净利润标准差调整加速度
GROWTH|NP_Q_STDADJ_ACCELERATION2|NP_Q_STDADJ_ACCELERATION2|single|2781|单季度扣非归母净利润标准差调整加速度(仅使用年报)|单季度扣非净利润标准差调整加速度年报口径
GROWTH|NP_TTM_STDADJ_ACCELERATION2|NP_TTM_STDADJ_ACCELERATION2|single|2826|TTM扣非归母净利润标准差调整加速度(仅使用年报)|TTM扣非净利润标准差调整加速度年报口径
GROWTH|NP_Q_AVGADJ_ACCELERATION|NP_Q_AVGADJ_ACCELERATION|single|2872|单季度扣非归母净利润均值调整加速度|单季度扣非净利润均值调整加速度
GROWTH|NP_TTM_AVGADJ_ACCELERATION|NP_TTM_AVGADJ_ACCELERATION|single|2918|TTM扣非归母净利润均值调整加速度|TTM扣非净利润均值调整加速度
GROWTH|NP_Q_AVGADJ_ACCELERATION2|NP_Q_AVGADJ_ACCELERATION2|single|2963|单季度扣非归母净利润均值调整加速度(仅使用年报)|单季度扣非净利润均值调整加速度年报口径
GROWTH|NP_TTM_AVGADJ_ACCELERATION2|NP_TTM_AVGADJ_ACCELERATION2|single|3010|TTM扣非归母净利润均值调整加速度(仅使用年报)|TTM扣非净利润均值调整加速度年报口径
GROWTH|NP_Q_STDADJ_PBADJ_ACCELERATION|NP_Q_STDADJ_PBADJ_ACCELERATION|single|3056|单季度扣非归母净利润标准差调整PB调整加速度|单季度扣非净利润标准差与PB调整加速度
GROWTH|ROE_DELTA_LOG_OLS_RESID|ROE_DELTA_LOG_OLS_RESID|single|3124|ROE单季度增长率自然对数回归残差(OLS)|单季度净利润同比变化对所有者权益回归残差
GROWTH|NP_G_LOG_OLS_RESID|NP_G_LOG_OLS_RESID|single|3156|净利润增长率自然对数回归残差(OLS)|当期单季度净利润对去年同期单季度净利润回归残差
VALUE|EP_TTM|EP_TTM|single|3198|TTM市盈率倒数|TTM市盈率倒数
VALUE|EP_OLS_TTM|EP_OLS_TTM|single|3224|TTM市盈率倒数(OLS)|TTM扣非归母净利润对市值回归残差
VALUE|EP_LOG_OLS_RESID|EP_LOG_OLS_RESID|single|3280|TTM市盈率自然对数回归残差(OLS)|TTM扣非归母净利润对市值回归残差
VALUE|CFP_LOG_OLS_RESID|CFP_LOG_OLS_RESID|single|3314|市现率TTM自然对数回归残差(OLS)|当期自由现金流对市值回归残差
VALUE|SP_LOG_OLS_RESID|SP_LOG_OLS_RESID|single|3347|市销率自然对数回归残差(OLS)|当期营业收入对市值回归残差
VALUE|BP_LOG_OLS_RESID|BP_LOG_OLS_RESID|single|3380|市净率自然对数回归残差(OLS)|当期净资产对市值回归残差
VALUE|BP_MRQ|BP_MRQ|single|3414|账面市值比|账面市值比
VALUE|PB_MRQ|PB_MRQ|single|3443|市净率|市净率
VALUE|EP_TTM_PCT_1Y|EP_TTM_PCT_1Y|single|3471|TTM市盈率倒数一年分位|TTM市盈率倒数一年分位
VALUE|BP_MRQ_PCT_1Y|BP_MRQ_PCT_1Y|single|3522|账面市值比一年分位|账面市值比一年分位
VALUE|DIVIDEND_RATE|DIVIDEND_RATE|single|3576|股息率|最近四个季度预案分红金额/总市值
VALUE|PB_ROE|PB_ROE|single|3604|PB_ROE|ln(PB)与ROE回归的残差
VALUE|PB_ROE2|PB_ROE2|single|3662|PB_ROE2|ln(PB)与ROE回归的残差(resid to ind and pe)
VALUE|DIV_RATIO|DIV_RATIO|single|3754|分红比率|分红/净利润，分子分母均为TTM口径
VALUE|DIV_RATIO2|DIV_RATIO2|single|3806|分红比率(负数置0)|分红/归母净利润，分子分母均为TTM口径
VOL|ATR_1M|ATR_1M|single|3874|一个月平均真实振幅|过去20个交易日日内平均真实振幅
VOL|STD_1M|STD_1M|single|3897|一个月波动率|过去20个交易日涨跌幅波动率
VOL|ATR_2M|ATR_2M|single|3922|两个月平均真实振幅|过去40个交易日日内平均真实振幅
VOL|STD_2M|STD_2M|single|3946|两个月波动率|过去40个交易日涨跌幅波动率
VOL|ATR_3M|ATR_3M|single|3969|三个月平均真实振幅|过去60个交易日日内平均真实振幅
VOL|STD_3M|STD_3M|single|3992|三个月波动率|过去60个交易日涨跌幅波动率
VOL|ATR_6M|ATR_6M|single|4015|六个月平均真实振幅|过去120个交易日日内平均真实振幅
VOL|STD_6M|STD_6M|single|4037|六个月波动率|过去120个交易日涨跌幅波动率
VOL|ATR_12M|ATR_12M|single|4060|十二个月平均真实振幅|过去250个交易日日内平均真实振幅
VOL|STD_12M|STD_12M|single|4082|十二个月波动率|过去250个交易日涨跌幅波动率
LIQUIDITY|TURNOVER_1M|TURNOVER_1M|single|4123|一个月日均换手|过去 20 个交易日换手率均值
LIQUIDITY|TURNOVER_2M|TURNOVER_2M|single|4145|两个月日均换手|过去40个交易日换手率均值
LIQUIDITY|TURNOVER_3M|TURNOVER_3M|single|4168|三个月日均换手|过去60个交易日换手率均值
LIQUIDITY|TURNOVER_6M|TURNOVER_6M|single|4192|六个月日均换手|过去120个交易日换手率均值
LIQUIDITY|TURNOVER_12M|TURNOVER_12M|single|4213|十二个月日均换手|过去250个交易日换手率均值
LIQUIDITY|MAX_TURN5DRANK_OVER20D|MAX_TURN5DRANK_OVER20D|single|4237|过去一个月最大5日换手率分位|过去20个交易日内出现过的最大5日换手率分位
LIQUIDITY|AMOUNT_1M|AMOUNT_1M|single|4299|过去一个月日均成交额|过去一个月日均成交额
LIQUIDITY|AMOUNT_MONTHEND|AMOUNT_MONTHEND|single|4320|月末成交额|月末成交额
LIQUIDITY|MIN_AMOUNT_5D|MIN_AMOUNT_5D|single|4340|过去五日最小成交额|过去五日最小成交额
REVERSE|REVERSE_1M_NONLIMIT|REVERSE_1M_NONLIMIT|single|4377|一个月剔除涨跌停收益率|过去20个交易日剔除涨跌停的累计涨跌幅
REVERSE|REVERSE_2M_NONLIMIT|REVERSE_2M_NONLIMIT|single|4401|两个月剔除涨跌停收益率|过去40个交易日剔除涨跌停的累计涨跌幅
REVERSE|REVERSE_3M_NONLIMIT|REVERSE_3M_NONLIMIT|single|4424|三个月剔除涨跌停收益率|过去60个交易日剔除涨跌停的累计涨跌幅
REVERSE|REVERSE_6M_NONLIMIT|REVERSE_6M_NONLIMIT|single|4447|六个月剔除涨跌停收益率|过去120个交易日剔除涨跌停的累计涨跌幅
REVERSE|REVERSE_12M_NONLIMIT|REVERSE_12M_NONLIMIT|single|4470|十二个月剔除涨跌停收益率|过去250个交易日剔除涨跌停的累计涨跌幅
REVERSE|REVERSE_2M_NONOPENLIMIT|REVERSE_2M_NONOPENLIMIT|single|4493|两个月剔除一字涨跌停收益率|过去40个交易日剔除一字涨跌停的累计涨跌幅
REVERSE|REVERSE_1M|REVERSE_1M|single|4522|一个月反转|过去20个交易日涨跌幅
REVERSE|REVERSE_2M|REVERSE_2M|single|4549|两个月反转|过去40个交易日涨跌幅
REVERSE|REVERSE_3M|REVERSE_3M|single|4576|三个月反转|过去60个交易日涨跌幅
REVERSE|REVERSE_6M|REVERSE_6M|single|4603|六个月反转|过去120个交易日涨跌幅
REVERSE|REVERSE_12M|REVERSE_12M|single|4629|十二个月反转|过去250个交易日涨跌幅
REVERSE|WINRATE_1M|WINRATE_1M|single|4655|一个月内持有5天胜率|过去20个交易日内任意一天入场持有5个交易日盈利的概率
REVERSE|WINRATE_2M|WINRATE_2M|single|4683|两个月内持有5天胜率|过去40个交易日内任意一天入场持有5个交易日盈利的概率
REVERSE|WINRATE_3M|WINRATE_3M|single|4713|三个月内持有5天胜率|过去60个交易日内任意一天入场持有5个交易日盈利的概率
REVERSE|WINRATE_6M|WINRATE_6M|single|4743|六个月内持有5天胜率|过去120个交易日内任意一天入场持有5个交易日盈利的概率
REVERSE|WINRATE_12M|WINRATE_12M|single|4774|十二个月内持有20天胜率|过去250个交易日内任意一天入场持有20个交易日盈利的概率
MOMENTUM|FUND_MKTCAP_CHG|FUND_MKTCAP_CHG|single|4851|公募基金加仓金额|公募基金每个季度前十大重仓股变化金额
MOMENTUM|QFII_MKTCAP|QFII_MKTCAP|single|4911|QFII持仓金额|QFII持仓金额
MOMENTUM|LONG_MOMENTUM|LONG_MOMENTUM|single|4947|长端动量|过去160个交易日超额涨跌幅
MOMENTUM|MOMENTUM_1M|MOMENTUM_1M|single|5017|一个月动量|过去20个交易日涨跌幅
MOMENTUM|MOMENTUM_2M|MOMENTUM_2M|single|5048|两个月动量|过去40个交易日涨跌幅
MOMENTUM|MOMENTUM_3M|MOMENTUM_3M|single|5079|三个月动量|过去60个交易日涨跌幅
MOMENTUM|MOMENTUM_6M|MOMENTUM_6M|single|5110|六个月动量|过去120个交易日涨跌幅
MOMENTUM|MOMENTUM_12M|MOMENTUM_12M|single|5140|十二个月动量|过去250个交易日涨跌幅
MOMENTUM|UMR_1M|UMR_1M|single|5170|1个月风险调整动量|过去10天真实波动作为权重的超额收益动量
MOMENTUM|UMR_2M|UMR_2M|single|5225|2个月风险溢价调整动量|过去10天真实波动作为权重的超额收益动量
MOMENTUM|UMR_3M|UMR_3M|single|5281|3个月风险溢价调整动量|过去10天真实波动作为权重的超额收益动量
MOMENTUM|UMR_6M|UMR_6M|single|5330|6个月风险溢价调整动量|过去10天真实波动作为权重的超额收益动量
MOMENTUM|UMR_12M|UMR_12M|single|5379|12个月风险溢价调整动量|过去10天真实波动作为权重的超额收益动量
MOMENTUM|ICM|ICM|single|5428|行业联合动量|过去20日涨幅前5日对应行业收益加权
MOMENTUM|VICM|VICM|single|5466|量价齐升行业联合动量|过去20日涨跌幅×成交量前5日对应行业收益加权
MOMENTUM|ICR|ICR|single|5504|行业联合反转|过去20日跌幅前15日对应行业收益加权
MOMENTUM|VICR|VICR|single|5544|量价齐跌行业联合反转|过去20日涨跌幅×成交量后15日对应行业收益加权
MOMENTUM|CMC|CMC|single|5582|行业联合动量复合因子|VICM-VICR
PEAD|AOG|AOG|single|5637|盈余公告次日开盘跳空超额|盈余公告次日开盘跳空超额
PEAD|NP_ADJUST|NP_ADJUST|single|5703|分析师盈利预期修正|分析师盈利预期修正
PEAD|CON_FORECAST_NP_3MCHG|CON_FORECAST_NP_3MCHG|single|5884|一致预期净利润三个月环比|朝阳永续归母净利润滚动一致预期三个月环比
SCALE|MKT_CAP|MKT_CAP|single|5951|总市值|总市值
SCALE|SM_MKT_CAP|SM_MKT_CAP|single|5975|小市值|总市值取负
SCALE|HOLDER_NUMBER|HOLDER_NUMBER|single|5997|股东户数|股东户数绝对值
SCALE|HOLDER_NUMBER_YOY|HOLDER_NUMBER_YOY|single|6030|股东户数同比变化|股东户数同比变化
SCALE|HOLDER_NUMBER_QOQ|HOLDER_NUMBER_QOQ|single|6066|股东户数环比变化|股东户数环比变化
SCALE|HOLDER_NUMBER_INCREASE_QS|HOLDER_NUMBER_INCREASE_QS|single|6101|股东户数连续增加季度数量|股东户数连续增加季度数量
SCALE|HOLDER_NUMBER_INCREASE|HOLDER_NUMBER_INCREASE|single|6148|股东户数连续增加比例|股东户数连续增加比例
""".strip()


def _pit_formula(field: str, *, report_version: str = "last") -> dict:
    return {
        "kind": "pit_latest",
        "field": field,
        "window": 1800,
        "preserve_pit_history": True,
        "report_version": report_version,
    }


def _quarter_formula(field: str, *, report_version: str = "last") -> dict:
    return {
        "kind": "quarter_from_ytd",
        "field": field,
        "window": 1800,
        "preserve_pit_history": True,
        "report_version": report_version,
    }


def _ttm_formula(field: str, *, report_version: str = "last") -> dict:
    return {
        "kind": "ttm_from_ytd",
        "field": field,
        "window": 1800,
        "preserve_pit_history": True,
        "report_version": report_version,
    }


def _ttm_from_q_formula(field: str, *, report_version: str = "last") -> dict:
    return {
        "kind": "ttm_from_q",
        "field": field,
        "window": 1800,
        "preserve_pit_history": True,
        "report_version": report_version,
    }


def _balance_ttm_formula(field: str, *, report_version: str = "last") -> dict:
    return {
        "kind": "balance_ttm_mean",
        "field": field,
        "window": 1800,
        "preserve_pit_history": True,
        "report_version": report_version,
    }


def _term(formula: dict, weight: float = 1.0, *, required: bool = False) -> dict:
    out = dict(formula)
    out["weight"] = float(weight)
    if required:
        out["required"] = True
    return out


_F_NP_PARENT_YTD = _pit_formula(_M_FIN_IS_ALL_NET_PROFIT_PARENT)
_F_NP_PARENT_Q = _quarter_formula(_M_FIN_IS_ALL_NET_PROFIT_PARENT)
_F_NP_PARENT_TTM = _ttm_formula(_M_FIN_IS_ALL_NET_PROFIT_PARENT)
_F_NP_TOTAL_Q = _quarter_formula(_M_FIN_IS_ALL_NET_PROFIT)
_F_NP_TOTAL_TTM = _pit_formula(_M_FIN_IS_ALL_NET_PROFIT_TTM)
_F_NONREC_YTD = _pit_formula(_M_FIN_IS_ALL_NON_RECURRING_PNL)
_F_NONREC_Q = _quarter_formula(_M_FIN_IS_ALL_NON_RECURRING_PNL)
_F_NONREC_TTM = _ttm_formula(_M_FIN_IS_ALL_NON_RECURRING_PNL)
_F_NP_LEGACY_YTD = {"kind": "linear_combo", "fillna": 0.0, "terms": [_term(_F_NP_PARENT_YTD, 1.0, required=True), _term(_F_NONREC_YTD, -1.0)], "window": 1800}
_F_NP_LEGACY_Q = {"kind": "linear_combo", "fillna": 0.0, "terms": [_term(_F_NP_PARENT_Q, 1.0, required=True), _term(_F_NONREC_Q, -1.0)], "window": 1800}
_F_NP_LEGACY_TTM = {"kind": "linear_combo", "fillna": 0.0, "terms": [_term(_F_NP_PARENT_TTM, 1.0, required=True), _term(_F_NONREC_TTM, -1.0)], "window": 1800}
_F_NP_DEDUCT_DIRECT_Q = _quarter_formula(_M_FIN_IS_ALL_NET_PROFIT_DEDUCT)
_F_NP_DEDUCT_DIRECT_TTM = _ttm_formula(_M_FIN_IS_ALL_NET_PROFIT_DEDUCT)
_F_ADJUSTED_NP_Q = _quarter_formula(_M_FIN_IS_ALL_ADJUSTED_NET_PROFIT)
_F_ADJ_NP_YTD = _F_NP_LEGACY_YTD
_F_ADJ_NP_Q = _F_NP_LEGACY_Q
_F_ADJ_NP_TTM = _F_NP_LEGACY_TTM
_F_OP_Q = _quarter_formula(_M_FIN_IS_ALL_OPERATING_REVENUE)
_F_OP_TTM = _ttm_formula(_M_FIN_IS_ALL_OPERATING_REVENUE)
_F_COST_Q = _quarter_formula(_M_FIN_IS_ALL_COST_OF_GOODS_SOLD)
_F_COST_TTM = _ttm_formula(_M_FIN_IS_ALL_COST_OF_GOODS_SOLD)
_F_GPM_TTM_RQ = {
    "kind": "linear_ratio",
    "terms": [_term(_F_OP_TTM, 1.0, required=True), _term(_F_COST_TTM, -1.0, required=True)],
    "denominator": _F_OP_TTM,
    "window": 1800,
}
_F_OPPROFIT_Q = _quarter_formula(_M_FIN_IS_ALL_PROFIT_FROM_OPERATION)
_F_OPPROFIT_TTM = _ttm_formula(_M_FIN_IS_ALL_PROFIT_FROM_OPERATION)
_F_TAX_Q = _quarter_formula(_M_FIN_IS_ALL_INCOME_TAX)
_F_TAX_TTM = _ttm_formula(_M_FIN_IS_ALL_INCOME_TAX)
_F_FIN_EXP_Q = _quarter_formula(_M_FIN_IS_ALL_FINANCING_EXPENSE)
_F_FIN_EXP_TTM = _ttm_formula(_M_FIN_IS_ALL_FINANCING_EXPENSE)
_F_GROSS_Q = _quarter_formula(_M_FIN_IS_ALL_GROSS_PROFIT)
_F_GROSS_TTM = _ttm_formula(_M_FIN_IS_ALL_GROSS_PROFIT)
_F_CFO_TTM = _ttm_formula(_M_FIN_CF_ALL_CFO)
_F_TOTAL_ASSETS = _pit_formula(_M_FIN_BS_ALL_TOTAL_ASSETS)
_F_TOTAL_LIABILITIES = _pit_formula(_M_FIN_BS_ALL_TOTAL_LIABILITIES)
_F_EQUITY_PARENT = _pit_formula(_M_FIN_BS_ALL_EQUITY_PARENT)
_F_TOTAL_ASSETS_TTM_AVG = _balance_ttm_formula(_M_FIN_BS_ALL_TOTAL_ASSETS)
_F_TOTAL_LIABILITIES_TTM_AVG = _balance_ttm_formula(_M_FIN_BS_ALL_TOTAL_LIABILITIES)
_F_EQUITY_PARENT_TTM_AVG = _balance_ttm_formula(_M_FIN_BS_ALL_EQUITY_PARENT)
_F_DEBT_Q = {
    "kind": "linear_combo",
    "fillna": 0.0,
    "terms": [
        _term(_pit_formula(_M_FIN_BS_ALL_SHORT_TERM_LOANS)),
        _term(_pit_formula(_M_FIN_BS_ALL_FINANCIAL_LIABILITIES)),
        _term(_pit_formula(_M_FIN_BS_ALL_NON_CURRENT_LIABILITY_DUE_ONE_YEAR)),
        _term(_pit_formula(_M_FIN_BS_ALL_SHORT_TERM_DEBT)),
        _term(_pit_formula(_M_FIN_BS_ALL_LONG_TERM_LOANS)),
        _term(_pit_formula(_M_FIN_BS_ALL_BOND_PAYABLE)),
        _term(_pit_formula(_M_FIN_BS_ALL_LONG_TERM_PAYABLE)),
        _term(_pit_formula(_M_FIN_BS_ALL_LIABILITIES_HOLD_FOR_SALE)),
    ],
    "window": 1800,
}
_F_DEBT_TTM_AVG = {
    "kind": "linear_combo",
    "fillna": 0.0,
    "terms": [
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_SHORT_TERM_LOANS)),
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_FINANCIAL_LIABILITIES)),
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_NON_CURRENT_LIABILITY_DUE_ONE_YEAR)),
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_SHORT_TERM_DEBT)),
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_LONG_TERM_LOANS)),
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_BOND_PAYABLE)),
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_LONG_TERM_PAYABLE)),
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_LIABILITIES_HOLD_FOR_SALE)),
    ],
    "window": 1800,
}
_F_ROIC_OPPROFIT_Q = _F_OPPROFIT_Q
_F_ROIC_OPPROFIT_TTM = _F_OPPROFIT_TTM
_F_ROIC_TAX_Q = _F_TAX_Q
_F_ROIC_TAX_TTM = _F_TAX_TTM
_F_ROIC_FIN_EXP_Q = _F_FIN_EXP_Q
_F_ROIC_FIN_EXP_TTM = _F_FIN_EXP_TTM
_F_ROIC_TOTAL_ASSETS = _F_TOTAL_ASSETS
_F_ROIC_TOTAL_LIABILITIES = _F_TOTAL_LIABILITIES
_F_ROIC_TOTAL_ASSETS_TTM_AVG = _F_TOTAL_ASSETS_TTM_AVG
_F_ROIC_TOTAL_LIABILITIES_TTM_AVG = _F_TOTAL_LIABILITIES_TTM_AVG
_F_ROIC_DEBT_Q = _F_DEBT_Q
_F_ROIC_DEBT_TTM_AVG = _F_DEBT_TTM_AVG
_F_ROE_Q = {"kind": "pit_latest", "field": "ricequant_cn_eq_stock_profit_1d_roe_q", "window": 1800, "preserve_pit_history": True, "status": "replicable"}
_F_ROE_TTM = {"kind": "pit_latest", "field": "ricequant_cn_eq_stock_profit_1d_roe_ttm", "window": 1800, "preserve_pit_history": True, "status": "replicable"}
_F_ROA_Q = {"kind": "pit_latest", "field": "ricequant_cn_eq_stock_profit_1d_roa_q", "window": 1800, "preserve_pit_history": True, "status": "replicable"}
_F_ROA_TTM = {"kind": "pit_latest", "field": "ricequant_cn_eq_stock_profit_1d_roa_ttm", "window": 1800, "preserve_pit_history": True, "status": "replicable"}
_F_EPS_Q = {
    "kind": "eps_from_np_shares",
    "np_source": _F_ADJUSTED_NP_Q,
    "shares_field": _M_SHARES_TOTAL,
    "window": 1800,
}
_F_EPS_TTM = {"kind": "eps_from_np_shares", "np_source": _F_NP_LEGACY_TTM, "shares_field": _M_SHARES_TOTAL, "window": 1800}
_F_ROIC_Q = {"kind": "pit_latest", "field": "ricequant_cn_eq_stock_profit_1d_roic_q", "window": 1800, "preserve_pit_history": True, "status": "replicable"}
_F_ROIC_TTM = {"kind": "pit_latest", "field": "ricequant_cn_eq_stock_profit_1d_roic_ttm", "window": 1800, "preserve_pit_history": True, "status": "replicable"}
_F_ACCTS_RECEIVABLE_TTM_AVG = {
    "kind": "linear_combo",
    "terms": [
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_BILL_ACCTS_RECEIVABLE), 1.0),
        _term(_balance_ttm_formula(_M_FIN_BS_ALL_BILL_RECEIVABLE), -1.0),
    ],
    "fillna": 0.0,
    "window": 1800,
}


_FORMULA_OVERRIDES = {
    "ROE_Q": {**_F_ROE_Q, "status": "replicable"},
    "ROE_TTM": {**_F_ROE_TTM, "status": "replicable"},
    "ROA_Q": {**_F_ROA_Q, "status": "replicable"},
    "ROA_TTM": {**_F_ROA_TTM, "status": "replicable"},
    "ROIC_Q": {**_F_ROIC_Q, "status": "replicable"},
    "ROIC_TTM": {**_F_ROIC_TTM, "status": "replicable"},
    "ADVOOPER": {
        "kind": "advooper_pct",
        "advance": _balance_ttm_formula(_M_FIN_BS_ALL_ADVANCE_FROM_CUSTOMERS),
        "contract": _balance_ttm_formula(_M_FIN_BS_ALL_CONTRACT_LIABILITIES),
        "revenue": _F_OP_TTM,
        "window": 1400,
        "status": "replicable",
    },
    "GPM_Q": {"kind": "linear_ratio", "terms": [_term(_F_OP_Q, 1.0, required=True), _term(_F_COST_Q, -1.0, required=True)], "denominator": _F_OP_Q, "window": 1800, "status": "replicable"},
    "GPM_TTM": {**_F_GPM_TTM_RQ, "status": "replicable"},
    "GPM_TTM_DELTA": {"kind": "history_measure", "source": _F_GPM_TTM_RQ, "measure": "yoy_diff", "lookback": 16, "window": 1800, "status": "replicable"},
    "NPM_Q": {"kind": "financial_ratio", "numerator": _F_NP_LEGACY_Q, "denominator": _F_OP_Q, "window": 1800, "status": "replicable"},
    "NPM_TTM": {"kind": "financial_ratio", "numerator": _F_NP_LEGACY_TTM, "denominator": _F_OP_TTM, "window": 1800, "status": "replicable"},
    "OP_TTM": {**_F_OP_TTM, "window": 1400, "status": "replicable"},
    "OP_TTM_YOY": {"kind": "history_measure", "source": _F_OP_TTM, "measure": "yoy", "lookback": 16, "window": 1800, "status": "replicable"},
    "OP_TTM_YOY_DELTA_Q": {"kind": "history_measure", "source": _F_OP_TTM, "measure": "qoq_diff_of_yoy", "lookback": 16, "window": 1800, "status": "replicable"},
    "OP_TTM_YOY_QOQ": {"kind": "history_measure", "source": _F_OP_TTM, "measure": "qoq_pct_of_yoy", "lookback": 16, "window": 1800, "status": "replicable"},
    # Single-quarter financial derivatives must keep the PIT report-period
    # sequence. Daily financial_1d *_mrq_0 fields lose that sequence here.
    "OP_YTD": {**_pit_formula(_M_FIN_IS_ALL_OPERATING_REVENUE), "window": 1400, "status": "replicable"},
    "OP_Q": {**_F_OP_Q, "window": 1400, "status": "replicable"},
    "NP_Q": {**_F_NP_LEGACY_Q, "window": 1400, "status": "replicable"},
    "NP_YTD": {**_F_NP_LEGACY_YTD, "window": 1400, "status": "replicable"},
    "NP_TTM": {**_F_NP_LEGACY_TTM, "window": 1400, "status": "replicable"},
    "NET_CASH_Q": {"kind": "quarter_from_ytd", "field": _M_FIN_CF_ALL_CFO, "window": 1400, "preserve_pit_history": True, "status": "replicable"},
    "NET_CASH_YTD": {"kind": "pit_latest", "field": _M_FIN_CF_ALL_CFO, "window": 1400, "preserve_pit_history": True, "status": "replicable"},
    "NET_CASH_TTM": {"kind": "ttm_from_ytd", "field": _M_FIN_CF_ALL_CFO, "window": 1400, "preserve_pit_history": True, "status": "replicable"},
    "ROE_RANK_STB_3Y": {"kind": "rank_stability_3y", "source": _F_ROE_TTM, "lookback": 12, "window": 1800, "legacy_listed_filter": True, "status": "replicable"},
    "REAL_INVENTOR_TTM": {"kind": "linear_ratio", "terms": [_term(_balance_ttm_formula(_M_FIN_BS_ALL_INVENTORY), 1.0, required=True), _term(_balance_ttm_formula(_M_FIN_BS_ALL_ADVANCE_FROM_CUSTOMERS), -1.0), _term(_balance_ttm_formula(_M_FIN_BS_ALL_CONTRACT_LIABILITIES), -1.0)], "numerator_fillna": 0.0, "denominator": _F_TOTAL_ASSETS_TTM_AVG, "window": 1800, "status": "replicable"},
    "REAL_INVENTOR": {"kind": "linear_ratio", "terms": [_term(_pit_formula(_M_FIN_BS_ALL_INVENTORY), 1.0, required=True), _term(_pit_formula(_M_FIN_BS_ALL_ADVANCE_FROM_CUSTOMERS), -1.0), _term(_pit_formula(_M_FIN_BS_ALL_CONTRACT_LIABILITIES), -1.0)], "numerator_fillna": 0.0, "denominator": _F_TOTAL_ASSETS, "window": 1800, "status": "replicable"},
    "TAKEUP": {"kind": "linear_ratio", "terms": [_term(_balance_ttm_formula(_M_FIN_BS_ALL_ACCTS_PAYABLE)), _term(_balance_ttm_formula(_M_FIN_BS_ALL_ADVANCE_FROM_CUSTOMERS)), _term(_balance_ttm_formula(_M_FIN_BS_ALL_CONTRACT_LIABILITIES)), _term(_F_ACCTS_RECEIVABLE_TTM_AVG, -1.0), _term(_balance_ttm_formula(_M_FIN_BS_ALL_PREPAYMENT), -1.0)], "numerator_fillna": 0.0, "denominator": _F_TOTAL_ASSETS_TTM_AVG, "window": 1800, "status": "replicable"},
    "IDOA": {"kind": "financial_ratio", "numerator": _F_DEBT_TTM_AVG, "denominator": _F_TOTAL_ASSETS_TTM_AVG, "window": 1800, "status": "replicable"},
    "INV": {"kind": "linear_ratio", "terms": [_term(_balance_ttm_formula(_M_FIN_BS_ALL_INVENTORY))], "numerator_fillna": 0.0, "denominator": _F_TOTAL_ASSETS_TTM_AVG, "window": 1800, "status": "replicable"},
    "FIX_CONST_IN_PROG": {"kind": "linear_ratio", "terms": [_term(_balance_ttm_formula(_M_FIN_BS_ALL_NET_FIXED_ASSETS), 1.0, required=True), _term(_balance_ttm_formula(_M_FIN_BS_ALL_CONSTRUCTION_IN_PROGRESS), 1.0, required=True)], "denominator": _F_TOTAL_ASSETS_TTM_AVG, "window": 1800, "status": "replicable"},
    "CASH_OF_NP_TTM": {
        "kind": "financial_ratio",
        "numerator": _F_CFO_TTM,
        "denominator": _F_NP_TOTAL_TTM,
        "window": 1800,
        "status": "replicable",
    },
    "NP2_Q_YOY": {"kind": "history_measure", "source": _F_NP_TOTAL_Q, "measure": "yoy", "lookback": 8, "window": 1800, "status": "replicable"},
    "NP_Q_YOY_QOQ2": {"kind": "history_measure", "source": _F_ADJ_NP_Q, "measure": "qoq_yoy", "quarter_filter": "exclude_q1", "lookback": 10, "window": 1800, "status": "replicable"},
    "NP_Q_YOY_QOQ3": {"kind": "history_measure", "source": _F_ADJ_NP_Q, "measure": "qoq_yoy", "quarter_filter": "exclude_annual", "lookback": 10, "window": 1800, "status": "replicable"},
    "SUE": {"kind": "history_surprise", "source": _F_NP_TOTAL_Q, "lookback": 16, "window": 1800, "status": "replicable"},
    "SUE_2ND": {"kind": "history_surprise", "source": _F_ADJ_NP_Q, "measure": "yoy_change", "lookback": 16, "window": 1800, "status": "replicable"},
    "UEPERC": {
        "kind": "matrix",
        "field": _M_TEMP_UEPERC,
        "window": 1,
        "status": "replicable",
    },
    # Legacy derived matrices: FY1/FY2 filters should be computed from
    # gogoal_cn_eq_stock_consensus_by_year_con_or_yoy/con_np_yoy in this consumer.
    "FORECAST_OP_YOY_FY1": {"kind": "forecast_yoy_by_fy", "field": _M_CONSENSUS_BY_YEAR_OR_YOY, "type_field": _M_CONSENSUS_BY_YEAR_NP_TYPE, "ann_field": _M_FIN_IS_ALL_OPERATING_REVENUE, "fy": 1, "window": 760, "ann_window": 1400, "status": "replicable"},
    "FORECAST_NP_YOY_FY1": {"kind": "forecast_yoy_by_fy", "field": _M_CONSENSUS_BY_YEAR_NP_YOY, "type_field": _M_CONSENSUS_BY_YEAR_NP_TYPE, "ann_field": _M_FIN_IS_ALL_OPERATING_REVENUE, "fy": 1, "window": 760, "ann_window": 1400, "status": "replicable"},
    "FORECAST_OP_YOY_FY2": {"kind": "forecast_yoy_by_fy", "field": _M_CONSENSUS_BY_YEAR_OR_YOY, "type_field": _M_CONSENSUS_BY_YEAR_NP_TYPE, "ann_field": _M_FIN_IS_ALL_OPERATING_REVENUE, "fy": 2, "window": 760, "ann_window": 1400, "status": "replicable"},
    "FORECAST_NP_YOY_FY2": {"kind": "forecast_yoy_by_fy", "field": _M_CONSENSUS_BY_YEAR_NP_YOY, "type_field": _M_CONSENSUS_BY_YEAR_NP_TYPE, "ann_field": _M_FIN_IS_ALL_OPERATING_REVENUE, "fy": 2, "window": 760, "ann_window": 1400, "status": "replicable"},
    "FORECAST_OP_YOY_FY1_WIND": {"kind": "wind_rolling_legacy_forecast", "anchor_field": _M_WIND_CONS_ROLL_OPER_REVENUE_YOY, "value_field": _M_WIND_CONS_ROLL_OPER_REVENUE_YOY2, "window": 760, "status": "replicable"},
    "FORECAST_OP_YOY_FY2_WIND": {"kind": "wind_rolling_legacy_forecast", "anchor_field": _M_WIND_CONS_ROLL_OPER_REVENUE_YOY2, "value_field": _M_WIND_CONS_ROLL_OPER_REVENUE_YOY2, "window": 760, "status": "replicable"},
    "FORECAST_NP_YOY_FY1_WIND": {"kind": "wind_rolling_legacy_forecast", "anchor_field": _M_WIND_CONS_ROLL_NET_PROFIT_YOY, "value_field": _M_WIND_CONS_ROLL_NET_PROFIT_YOY2, "window": 760, "status": "replicable"},
    "FORECAST_NP_YOY_FY2_WIND": {"kind": "wind_rolling_legacy_forecast", "anchor_field": _M_WIND_CONS_ROLL_NET_PROFIT_YOY2, "value_field": _M_WIND_CONS_ROLL_NET_PROFIT_YOY2, "window": 760, "status": "replicable"},
    "ROE_PROTECTOR": {"kind": "roe_protector", "status": "replicable"},
    "OP_Q_YOY_STB_2Y": {"kind": "history_measure", "source": _F_OP_Q, "measure": "stability_2y", "lookback": 16, "window": 1800, "status": "replicable"},
    "OP_TTM_YOY_STB_2Y": {"kind": "history_measure", "source": _F_OP_TTM, "measure": "stability_2y", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_Q_YOY_STB_2Y": {"kind": "history_measure", "source": _F_ADJ_NP_Q, "measure": "stability_2y", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_TTM_YOY_STB_2Y": {"kind": "history_measure", "source": _F_ADJ_NP_TTM, "measure": "stability_2y", "lookback": 16, "window": 1800, "status": "replicable"},
    "EPS_ACCELERATION": {"kind": "history_measure", "source": _F_EPS_Q, "measure": "stdadj_acceleration", "quarter_filter": "exclude_q1", "lookback": 16, "window": 1800, "status": "replicable"},
    "EPS_ACCELERATION2": {"kind": "history_measure", "source": _F_EPS_Q, "measure": "stdadj_acceleration", "quarter_filter": "exclude_annual", "lookback": 16, "window": 1800, "status": "replicable"},
    "EPS_ACCELERATION3": {"kind": "history_measure", "source": _F_EPS_Q, "measure": "stdadj_acceleration", "lookback": 16, "window": 1800, "status": "replicable"},
    "EPS_TTM_ACCELERATION": {"kind": "history_measure", "source": _F_EPS_TTM, "measure": "stdadj_acceleration", "quarter_filter": "exclude_q1", "lookback": 16, "window": 1800, "status": "replicable"},
    "EPS_TTM_ACCELERATION2": {"kind": "history_measure", "source": _F_EPS_TTM, "measure": "stdadj_acceleration", "quarter_filter": "exclude_annual", "lookback": 16, "window": 1800, "status": "replicable"},
    "EPS_TTM_ACCELERATION3": {"kind": "history_measure", "source": _F_EPS_TTM, "measure": "stdadj_acceleration", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_TTM_ACCELERATION": {"kind": "history_measure", "source": _F_NP_LEGACY_TTM, "measure": "qoq_diff_of_yoy", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_TTM_ACCELERATION2": {"kind": "history_measure", "source": _F_NP_LEGACY_TTM, "measure": "qoq_diff_of_yoy", "quarter_filter": "exclude_q1", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_TTM_ACCELERATION3": {"kind": "history_measure", "source": _F_NP_LEGACY_TTM, "measure": "qoq_diff_of_yoy", "quarter_filter": "exclude_annual", "lookback": 16, "window": 1800, "status": "replicable"},
    "OP_TTM_ACCELERATION": {"kind": "history_measure", "source": _F_OP_TTM, "measure": "qoq_diff_of_yoy", "lookback": 16, "window": 1800, "status": "replicable"},
    "OP_TTM_ACCELERATION2": {"kind": "history_measure", "source": _F_OP_TTM, "measure": "qoq_diff_of_yoy", "quarter_filter": "exclude_q1", "lookback": 16, "window": 1800, "status": "replicable"},
    "OP_TTM_ACCELERATION3": {"kind": "history_measure", "source": _F_OP_TTM, "measure": "qoq_diff_of_yoy", "quarter_filter": "exclude_annual", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_Q_STDADJ_ACCELERATION": {"kind": "history_measure", "source": _F_ADJ_NP_Q, "measure": "stdadj_acceleration", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_TTM_STDADJ_ACCELERATION": {"kind": "history_measure", "source": _F_ADJ_NP_TTM, "measure": "stdadj_acceleration", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_Q_STDADJ_ACCELERATION2": {"kind": "history_measure", "source": _F_ADJ_NP_Q, "measure": "stdadj_acceleration", "quarter_filter": "exclude_q1", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_TTM_STDADJ_ACCELERATION2": {"kind": "history_measure", "source": _F_ADJ_NP_TTM, "measure": "stdadj_acceleration", "quarter_filter": "exclude_q1", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_Q_AVGADJ_ACCELERATION": {"kind": "history_measure", "source": _F_ADJUSTED_NP_Q, "measure": "avgadj_acceleration", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_TTM_AVGADJ_ACCELERATION": {"kind": "history_measure", "source": _F_ADJ_NP_TTM, "measure": "avgadj_acceleration", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_Q_AVGADJ_ACCELERATION2": {"kind": "history_measure", "source": _F_ADJUSTED_NP_Q, "measure": "avgadj_acceleration", "quarter_filter": "exclude_q1", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_TTM_AVGADJ_ACCELERATION2": {"kind": "history_measure", "source": _F_ADJ_NP_TTM, "measure": "avgadj_acceleration", "quarter_filter": "exclude_q1", "lookback": 16, "window": 1800, "status": "replicable"},
    "NP_Q_STDADJ_PBADJ_ACCELERATION": {"kind": "history_measure", "source": _F_ADJ_NP_Q, "measure": "stdadj_acceleration", "lookback": 16, "window": 1800, "status": "replicable"},
    "ROE_DELTA_LOG_OLS_RESID": {"kind": "z_ols_resid", "y_field": _M_PROFIT_INC_NET_PROFIT_TTM, "x_field": _M_FIN_BS_ALL_EQUITY_PARENT, "x_window": 1800, "x_preserve_pit_history": True, "status": "replicable"},
    "NP_G_LOG_OLS_RESID": {"kind": "z_ols_resid", "y_field": _M_PROFIT_INC_NET_PROFIT_TTM, "x_field": _M_FIN_NP_PARENT_TTM0, "status": "replicable"},
    "EP_TTM": {"kind": "legacy_deduct_ttm_over_mv", "status": "replicable"},
    "EP_OLS_TTM": {"kind": "legacy_deduct_ttm_ols", "status": "replicable"},
    "EP_LOG_OLS_RESID": {
        "kind": "legacy_log_ols_resid",
        "y_field": _M_FIN_IS_ALL_NET_PROFIT_PARENT,
        "x_field": _M_WIND_VALINFO_S_VAL_MV,
        "y_window": 1800,
        "y_sparse_ffill": True,
        "status": "replicable",
    },
    "BP_LOG_OLS_RESID": {"kind": "z_ols_resid", "y_field": _M_FIN_BS_ALL_EQUITY_PARENT, "x_field": _M_MARKET_CAP, "y_window": 1800, "y_preserve_pit_history": True, "status": "replicable"},
    "ROE_LOG_OLS_RESID": {"kind": "z_ols_resid", "y_field": _M_FIN_IS_ALL_NP_PARENT_TTM, "x_field": _M_FIN_BS_ALL_EQUITY_PARENT, "y_window": 1800, "x_window": 1800, "y_preserve_pit_history": True, "x_preserve_pit_history": True, "status": "replicable"},
    "BP_MRQ": {"kind": "inverse", "field": _M_PB, "window": 1, "status": "replicable"},
    "PB_MRQ": {"kind": "matrix", "field": _M_PB, "window": 1, "status": "replicable"},
    "EP_TTM_PCT_1Y": {"kind": "legacy_deduct_ttm_over_mv", "status": "replicable"},
    "BP_MRQ_PCT_1Y": {"kind": "inverse", "field": _M_PB, "window": 1, "status": "replicable"},
    "DIVIDEND_RATE": {"kind": "matrix", "field": _M_DIVIDEND_YIELD, "window": 1, "status": "replicable"},
    "PB_ROE": {"kind": "pb_roe_resid", "status": "replicable"},
    "PB_ROE2": {"kind": "pb_roe_resid", "industry_pe_adjust": True, "pe_field": _M_PE_PB_ROE2, "status": "replicable"},
    "SP_LOG_OLS_RESID": {"kind": "legacy_log_ols_resid", "y_field": _M_OPERATING_REVENUE_TTM, "x_field": _M_MARKET_CAP, "y_sparse_ffill": True, "status": "replicable"},
    "DIV_RATIO": {"kind": "legacy_rq_div_ratio", "dividend_amount_field": _M_FIN_DIVIDEND_TTM0, "fillna": 0.0, "status": "replicable"},
    "DIV_RATIO2": {
        "kind": "legacy_rq_div_ratio",
        "dividend_amount_field": _M_FIN_DIVIDEND_TTM0,
        "fillna": 0.0,
        "clip_lower": 0.0,
        "status": "replicable",
    },
    "ATR_1M": {"kind": "atr_mean", "window": 20, "min_periods": 10, "status": "replicable"},
    "ATR_2M": {"kind": "atr_mean", "window": 40, "min_periods": 35, "status": "replicable"},
    "ATR_3M": {"kind": "atr_mean", "window": 60, "min_periods": 30, "status": "replicable"},
    "ATR_6M": {"kind": "atr_mean", "window": 120, "min_periods": 100, "status": "replicable"},
    "ATR_12M": {"kind": "atr_mean", "window": 250, "min_periods": 200, "status": "replicable"},
    "STD_1M": {"kind": "return_std", "window": 20, "min_periods": 15, "status": "replicable"},
    "STD_2M": {"kind": "return_std", "window": 40, "min_periods": 35, "status": "replicable"},
    "STD_3M": {"kind": "return_std", "window": 60, "min_periods": 45, "status": "replicable"},
    "STD_6M": {"kind": "return_std", "window": 120, "min_periods": 100, "status": "replicable"},
    "STD_12M": {"kind": "return_std", "window": 250, "min_periods": 200, "status": "replicable"},
    "TURNOVER_1M": {"kind": "legacy_total_share_turnover_mean", "window": 20, "min_periods": 15, "status": "replicable"},
    "TURNOVER_2M": {"kind": "legacy_total_share_turnover_mean", "window": 40, "min_periods": 35, "status": "replicable"},
    "TURNOVER_3M": {"kind": "legacy_total_share_turnover_mean", "window": 60, "min_periods": 45, "status": "replicable"},
    "TURNOVER_6M": {"kind": "legacy_total_share_turnover_mean", "window": 120, "min_periods": 100, "status": "replicable"},
    "TURNOVER_12M": {"kind": "legacy_total_share_turnover_mean", "window": 250, "min_periods": 200, "status": "replicable"},
    "MAX_TURN5DRANK_OVER20D": {
        "kind": "max_legacy_total_share_turn5d_rank",
        "window": 20,
        "rank_window": 5,
        "history_start": _LEGACY_TURN5D_RANK_HISTORY_START,
        "history_window": _LEGACY_TURN5D_RANK_HISTORY_WINDOW,
        "min_periods": 15,
        "status": "replicable",
    },
    "AMOUNT_1M": {"kind": "rolling_mean", "field": _M_AMOUNT, "window": 20, "min_periods": 15, "status": "replicable"},
    "AMOUNT_MONTHEND": {"kind": "matrix", "field": _M_AMOUNT, "window": 1, "status": "replicable"},
    "MIN_AMOUNT_5D": {"kind": "rolling_min", "field": _M_AMOUNT, "window": 5, "min_periods": 5, "status": "replicable"},
    "REVERSE_1M_NONLIMIT": {"kind": "reverse_nonlimit_log", "window": 20, "min_periods": 15, "status": "replicable"},
    "REVERSE_2M_NONLIMIT": {"kind": "reverse_nonlimit_log", "window": 40, "min_periods": 35, "status": "replicable"},
    "REVERSE_3M_NONLIMIT": {"kind": "reverse_nonlimit_log", "window": 60, "min_periods": 45, "status": "replicable"},
    "REVERSE_6M_NONLIMIT": {"kind": "reverse_nonlimit_log", "window": 120, "min_periods": 100, "status": "replicable"},
    "REVERSE_12M_NONLIMIT": {"kind": "reverse_nonlimit_log", "window": 250, "min_periods": 225, "status": "replicable"},
    "REVERSE_2M_NONOPENLIMIT": {"kind": "reverse_nonopenlimit_log", "window": 40, "min_periods": 35, "status": "replicable"},
    "REVERSE_1M": {"kind": "pct_change", "field": _M_CLOSE, "window": 20, "min_periods": 15, "sign": -1.0, "status": "replicable"},
    "REVERSE_2M": {"kind": "pct_change", "field": _M_CLOSE, "window": 40, "min_periods": 35, "sign": -1.0, "status": "replicable"},
    "REVERSE_3M": {"kind": "pct_change", "field": _M_CLOSE, "window": 60, "min_periods": 45, "sign": -1.0, "status": "replicable"},
    "REVERSE_6M": {"kind": "pct_change", "field": _M_CLOSE, "window": 120, "min_periods": 100, "sign": -1.0, "status": "replicable"},
    "REVERSE_12M": {"kind": "pct_change", "field": _M_CLOSE, "window": 250, "min_periods": 225, "sign": -1.0, "status": "replicable"},
    "WINRATE_1M": {"kind": "winrate", "field": _M_CLOSE, "window": 20, "min_periods": 15, "hold": 5, "status": "replicable"},
    "WINRATE_2M": {"kind": "winrate", "field": _M_CLOSE, "window": 40, "min_periods": 35, "hold": 5, "status": "replicable"},
    "WINRATE_3M": {"kind": "winrate", "field": _M_CLOSE, "window": 60, "min_periods": 45, "hold": 5, "status": "replicable"},
    "WINRATE_6M": {"kind": "winrate", "field": _M_CLOSE, "window": 120, "min_periods": 100, "hold": 5, "status": "replicable"},
    "WINRATE_12M": {"kind": "winrate", "field": _M_CLOSE, "window": 250, "min_periods": 225, "hold": 20, "status": "replicable"},
    "FUND_MKTCAP_CHG": {"kind": "fund_holding_change_value", "status": "replicable"},
    "QFII_MKTCAP": {"kind": "qfii_holding", "status": "replicable"},
    "LONG_MOMENTUM": {"kind": "long_momentum", "window": 160, "neutralize_window": 20, "status": "replicable"},
    "MOMENTUM_1M": {"kind": "pct_change", "field": _M_CLOSE, "window": 20, "min_periods": 15, "sign": 1.0, "status": "replicable"},
    "MOMENTUM_2M": {"kind": "pct_change", "field": _M_CLOSE, "window": 40, "min_periods": 35, "sign": 1.0, "status": "replicable"},
    "MOMENTUM_3M": {"kind": "pct_change", "field": _M_CLOSE, "window": 60, "min_periods": 45, "sign": 1.0, "status": "replicable"},
    "MOMENTUM_6M": {"kind": "pct_change", "field": _M_CLOSE, "window": 120, "min_periods": 100, "sign": 1.0, "status": "replicable"},
    "MOMENTUM_12M": {"kind": "pct_change", "field": _M_CLOSE, "window": 250, "min_periods": 225, "sign": 1.0, "status": "replicable"},
    "UMR_1M": {"kind": "umr", "window": 20, "risk_window": 10, "benchmark_field": _M_WIND_INDEX_CLOSE, "benchmark_code": "881001.WI", "status": "replicable"},
    "UMR_2M": {"kind": "umr", "window": 40, "risk_window": 10, "benchmark_field": _M_WIND_INDEX_CLOSE, "benchmark_code": "881001.WI", "status": "replicable"},
    "UMR_3M": {"kind": "umr", "window": 60, "risk_window": 10, "benchmark_field": _M_WIND_INDEX_CLOSE, "benchmark_code": "881001.WI", "status": "replicable"},
    "UMR_6M": {"kind": "umr", "window": 120, "risk_window": 10, "benchmark_field": _M_WIND_INDEX_CLOSE, "benchmark_code": "881001.WI", "status": "replicable"},
    "UMR_12M": {"kind": "umr", "window": 250, "risk_window": 10, "benchmark_field": _M_WIND_INDEX_CLOSE, "benchmark_code": "881001.WI", "status": "replicable"},
    "ICM": {"kind": "industry_combo", "mode": "icm", "window": 20, "industry_index_field": _M_RQ_INDEX_CLOSE, "status": "replicable"},
    "VICM": {"kind": "industry_combo", "mode": "vicm", "window": 20, "industry_index_field": _M_RQ_INDEX_CLOSE, "status": "replicable"},
    "ICR": {"kind": "industry_combo", "mode": "icr", "window": 20, "industry_index_field": _M_RQ_INDEX_CLOSE, "status": "replicable"},
    "VICR": {"kind": "industry_combo", "mode": "vicr", "window": 20, "industry_index_field": _M_RQ_INDEX_CLOSE, "status": "replicable"},
    "CMC": {"kind": "industry_combo_cmc", "window": 20, "status": "replicable"},
    "AOG": {
        "kind": "aog",
        "window": 520,
        "benchmark_open_field": _M_WIND_INDEX_OPEN,
        "benchmark_preclose_field": _M_WIND_INDEX_PRECLOSE,
        "benchmark_code": "000905.SH",
        "event_fields": (
            _M_WIND_AOG_INCOME_EVENT,
            _M_WIND_AOG_PROFITEXPRESS_EVENT,
            _M_WIND_AOG_PROFITNOTICE_EVENT,
        ),
        "status": "replicable",
    },
    "NP_ADJUST": {"kind": "matrix", "field": _M_TEMP_NP_ADJUST, "window": 1, "status": "replicable"},
    "CON_FORECAST_NP_3MCHG": {"kind": "pct_change", "field": _M_CONSENSUS_NP_ROLL, "window": 60, "min_periods": 40, "sign": 1.0, "status": "replicable"},
    "CASH_EQUI": {
        "kind": "advooper_pct",
        "advance": _balance_ttm_formula(_M_FIN_BS_ALL_ADVANCE_FROM_CUSTOMERS),
        "contract": _balance_ttm_formula(_M_FIN_BS_ALL_CONTRACT_LIABILITIES),
        "revenue": _F_OP_TTM,
        "window": 1400,
        "status": "replicable",
    },
    "CFP_LOG_OLS_RESID": {
        "kind": "legacy_log_ols_resid",
        "y_field": _M_WIND_VALINFO_NET_INCR_CASH_CASH_EQU_TTM,
        "x_field": _M_WIND_VALINFO_S_VAL_MV,
        "status": "replicable",
    },
    "SUR": {"kind": "history_surprise", "source": _F_OP_Q, "lookback": 16, "window": 1800, "status": "replicable"},
    "MKT_CAP": {"kind": "matrix", "field": _M_MARKET_CAP, "window": 1, "status": "replicable"},
    "SM_MKT_CAP": {"kind": "matrix", "field": _M_MARKET_CAP, "window": 1, "scale": -1.0, "status": "replicable"},
    "HOLDER_NUMBER": {
        "kind": "pit_latest",
        "field": _M_HOLDER_NUMBER,
        "window": 1400,
        "dependency_preserve_pit_history": True,
        "status": "replicable",
    },
    "HOLDER_NUMBER_YOY": {"kind": "report_period_pct_change", "field": _M_HOLDER_NUMBER, "window": 1400, "lag": 4, "preserve_pit_history": True, "legacy_trade_ann_select": True, "status": "replicable"},
    "HOLDER_NUMBER_QOQ": {"kind": "report_period_pct_change", "field": _M_HOLDER_NUMBER, "window": 520, "lag": 1, "preserve_pit_history": True, "legacy_trade_ann_select": True, "status": "replicable"},
    "HOLDER_NUMBER_INCREASE_QS": {"kind": "report_period_consecutive_change_count", "field": _M_HOLDER_NUMBER, "window": 1400, "preserve_pit_history": True, "status": "replicable"},
    "HOLDER_NUMBER_INCREASE": {"kind": "report_period_consecutive_change_ratio", "field": _M_HOLDER_NUMBER, "window": 1400, "preserve_pit_history": True, "legacy_trade_ann_select": True, "status": "replicable"},
}


def _parse_methods() -> list[dict]:
    rows = []
    for line in _METHODS.splitlines():
        category, method, base_code, output_kind, lineno, name, desc = line.split("|", 6)
        rows.append({
            "legacy_category": category,
            "method": method,
            "base_code": base_code,
            "output_kind": output_kind,
            "line": int(lineno),
            "factor_name": name,
            "description": desc,
        })
    return rows


def _nan_like(data: dict) -> pd.Series:
    frame = next(iter(data.values()))
    return pd.Series(np.nan, index=frame.columns)


def _last(df: pd.DataFrame) -> pd.Series:
    return df.iloc[-1].replace([np.inf, -np.inf], np.nan)


def _code_candidates(code: str) -> tuple[str, ...]:
    text = str(code)
    candidates = [text]
    suffix_map = {
        ".SH": ".XSHG",
        ".SZ": ".XSHE",
        ".BJ": ".BJSE",
        ".XSHG": ".SH",
        ".XSHE": ".SZ",
        ".BJSE": ".BJ",
    }
    for src, dst in suffix_map.items():
        if text.endswith(src):
            candidates.append(text[: -len(src)] + dst)
    return tuple(dict.fromkeys(candidates))


def _column_by_code(df: pd.DataFrame, code: str) -> pd.Series | None:
    for candidate in _code_candidates(code):
        if candidate in df.columns:
            return df[candidate]
    return None


def _valid_count_mask(df: pd.DataFrame, min_periods: int) -> pd.Series:
    return df.notna().sum() >= min_periods


def _traded_mask(data: dict, index: pd.Index, columns: pd.Index) -> pd.DataFrame | None:
    amount = data.get(_M_AMOUNT)
    if amount is None:
        return None
    return amount.gt(0).reindex(index=index, columns=columns).fillna(False)


def _traded_price_frame(data: dict, field: str) -> pd.DataFrame:
    df = data[field]
    mask = _traded_mask(data, df.index, df.columns)
    if mask is None:
        return df
    return df.where(mask)


def _legacy_circulation_share_turnover_frame(data: dict) -> pd.DataFrame:
    volume = data[_M_VOLUME]
    shares = data[_M_SHARES_CIRCULATION_A].reindex(index=volume.index, columns=volume.columns)
    return volume / shares.where(shares != 0) * 100.0


def _legacy_total_share_turnover_frame(data: dict) -> pd.DataFrame:
    volume = data[_M_VOLUME]
    shares = data[_M_SHARES_TOTAL].reindex(index=volume.index, columns=volume.columns)
    return volume / shares.where(shares != 0) * 100.0


def _tail_rolling_pct_rank_by_column(values: pd.DataFrame, tail_window: int, history_window: int) -> pd.DataFrame:
    """Percentile rank of each tail observation in its own rolling history."""
    tail_index = values.index[-tail_window:]
    out = pd.DataFrame(np.nan, index=tail_index, columns=values.columns, dtype="float64")
    arr = values.to_numpy(dtype="float64", copy=False)
    n_rows, n_cols = arr.shape
    start = max(0, n_rows - tail_window)
    for col_pos in range(n_cols):
        col = arr[:, col_pos]
        for row_pos in range(start, n_rows):
            current = col[row_pos]
            if np.isnan(current):
                continue
            history = col[max(0, row_pos - history_window + 1): row_pos + 1]
            history = history[~np.isnan(history)]
            n = history.size
            if n == 0:
                continue
            less = np.count_nonzero(history < current)
            equal = np.count_nonzero(history == current)
            out.iat[row_pos - start, col_pos] = (less + (equal + 1.0) / 2.0) / n
    return out


def _legacy_log_measure(series: pd.Series) -> pd.Series:
    return np.sign(series) * np.log(series.abs() + 1.0)


def _legacy_quantile_winsor_sample(series: pd.Series) -> pd.Series:
    s = series.dropna()
    if s.empty:
        return s
    return s[(s < s.quantile(0.995)) & (s > s.quantile(0.005))]


def _legacy_log_ols_resid(y: pd.Series, x: pd.Series) -> pd.Series:
    y = _legacy_quantile_winsor_sample(y)
    x = _legacy_quantile_winsor_sample(x)
    common = y.index.intersection(x.index)
    out = pd.Series(np.nan, index=y.index.union(x.index), dtype=float)
    if len(common) < 2:
        return out
    frame = pd.concat([y.loc[common], x.loc[common]], axis=1).dropna()
    if len(frame) < 2:
        return out
    yy = _legacy_log_measure(frame.iloc[:, 0]).to_numpy(dtype=float)
    xx = _legacy_log_measure(frame.iloc[:, 1]).to_numpy(dtype=float)
    denom = float(np.dot(xx, xx))
    if denom == 0.0 or not np.isfinite(denom):
        return out
    beta = float(np.dot(xx, yy) / denom)
    resid = pd.Series(yy - beta * xx, index=frame.index)
    resid = _legacy_quantile_winsor_sample(resid)
    out.loc[resid.index] = resid
    return out


def _unique_tail(df: pd.DataFrame, n: int) -> pd.DataFrame:
    values = df.to_numpy(dtype=float, copy=False)
    out = np.full((n, values.shape[1]), np.nan, dtype=float)
    for j in range(values.shape[1]):
        s = values[:, j]
        s = s[~np.isnan(s)]
        if s.size == 0:
            continue
        changed = np.empty(s.size, dtype=bool)
        changed[0] = True
        changed[1:] = s[1:] != s[:-1]
        vals = s[changed][-n:]
        out[n - vals.size :, j] = vals
    return pd.DataFrame(out, index=range(n), columns=df.columns, dtype=float)


_QUARTER_END_MONTHDAYS = {"0331", "0630", "0930", "1231"}


def _pit_by_biz_frame(df: pd.DataFrame, *, report_version: str = "last") -> pd.DataFrame:
    ann_name, biz_name = df.index.names[:2]
    ann_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(ann_name)))
    biz_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(biz_name)))
    quarter_mask = biz_values.strftime("%m%d").isin(_QUARTER_END_MONTHDAYS)
    if not bool(np.any(quarter_mask)):
        return pd.DataFrame(np.nan, index=pd.DatetimeIndex([], name="biz_date"), columns=df.columns, dtype=float)
    positions = np.flatnonzero(quarter_mask)
    order = np.lexsort((ann_values.asi8[positions], biz_values.asi8[positions]))
    ordered = df.iloc[positions[order]]
    ordered_biz = pd.DatetimeIndex(biz_values[positions][order], name="biz_date")
    grouped = ordered.groupby(ordered_biz, sort=True)
    if report_version == "first":
        out = grouped.first()
    else:
        out = grouped.last()
    out.columns.name = df.columns.name
    return out.reindex(columns=df.columns)


def _pit_last_by_biz_frame(df: pd.DataFrame) -> pd.DataFrame:
    return _pit_by_biz_frame(df, report_version="last")


def _pit_first_by_biz_frame(df: pd.DataFrame) -> pd.DataFrame:
    return _pit_by_biz_frame(df, report_version="first")


def _pit_history_by_biz_frame(df: pd.DataFrame, formula: dict) -> pd.DataFrame:
    return _pit_by_biz_frame(df, report_version=str(formula.get("report_version", "last")))


def _tail_non_nan_by_column(values: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    tail = np.full((n, values.shape[1]), np.nan, dtype=float)
    selected = np.zeros(values.shape, dtype=bool)
    for j in range(values.shape[1]):
        pos = np.flatnonzero(~np.isnan(values[:, j]))
        if pos.size == 0:
            continue
        pos = pos[-n:]
        selected[pos, j] = True
        vals = values[pos, j]
        tail[n - vals.size :, j] = vals
    return tail, selected


def _pit_unique_tail_by_biz(df: pd.DataFrame, n: int) -> pd.DataFrame:
    if not isinstance(df.index, pd.MultiIndex) or df.index.nlevels != 2:
        return _unique_tail(df, n)
    latest = _pit_last_by_biz_frame(df)
    out, _ = _tail_non_nan_by_column(latest.to_numpy(dtype=float, copy=False), n)
    return pd.DataFrame(out, index=range(n), columns=df.columns, dtype=float)


def _compact_tail_by_column(df: pd.DataFrame, n: int) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(np.nan, index=range(n), columns=df.columns, dtype=float)
    out, _ = _tail_non_nan_by_column(df.to_numpy(dtype=float, copy=False), n)
    return pd.DataFrame(out, index=range(n), columns=df.columns, dtype=float)


def _sparse_tail_by_column(df: pd.DataFrame, n: int) -> pd.DataFrame:
    if df.empty:
        return df
    _, selected = _tail_non_nan_by_column(df.to_numpy(dtype=float, copy=False), n)
    row_mask = selected.any(axis=1)
    if not bool(np.any(row_mask)):
        return pd.DataFrame(np.nan, index=df.index[:0], columns=df.columns, dtype=float)
    out = df.where(selected).iloc[row_mask]
    out.columns.name = df.columns.name
    return out.reindex(columns=df.columns)


def _pit_latest_history_by_biz(
    df: pd.DataFrame,
    n: int,
    *,
    compact: bool = False,
    report_version: str = "last",
) -> pd.DataFrame:
    if not isinstance(df.index, pd.MultiIndex) or df.index.nlevels != 2:
        values = _unique_tail(df, n)
        return values
    latest = _pit_by_biz_frame(df, report_version=report_version)
    if compact:
        return _compact_tail_by_column(latest, n)
    _, selected = _tail_non_nan_by_column(latest.to_numpy(dtype=float, copy=False), n)
    row_mask = selected.any(axis=1)
    if not bool(np.any(row_mask)):
        return pd.DataFrame(np.nan, index=pd.DatetimeIndex([], name="biz_date"), columns=df.columns, dtype=float)
    out = latest.where(selected).iloc[row_mask]
    out.columns.name = df.columns.name
    return out.reindex(columns=df.columns)


def _quarter_from_ytd_history(ytd: pd.DataFrame) -> pd.DataFrame:
    if ytd.empty:
        return ytd
    index = pd.DatetimeIndex(pd.to_datetime(ytd.index))
    prev = ytd.shift(1)
    prev_index = pd.Series(index, index=ytd.index).shift(1)
    same_year = pd.Series(index.year, index=ytd.index).eq(prev_index.dt.year).to_numpy()
    is_q1 = index.quarter == 1
    out = ytd - prev
    out.loc[is_q1 | ~same_year] = ytd.loc[is_q1 | ~same_year]
    return out


def _ttm_from_ytd_history(ytd: pd.DataFrame) -> pd.DataFrame:
    if ytd.empty:
        return ytd
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    source = source.sort_index()
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()

    lag_1q = _report_period_lag_frame(source, 1)
    lag_2q = _report_period_lag_frame(source, 2)
    lag_3q = _report_period_lag_frame(source, 3)
    lag_1y = _report_period_lag_frame(source, 4)

    out = pd.DataFrame(np.nan, index=source.index, columns=source.columns, dtype=float)
    mmdd = source.index.strftime("%m%d")
    out.loc[mmdd == "1231"] = source.loc[mmdd == "1231"]
    out.loc[mmdd == "0930"] = source.loc[mmdd == "0930"] + lag_3q.loc[mmdd == "0930"] - lag_1y.loc[mmdd == "0930"]
    out.loc[mmdd == "0630"] = source.loc[mmdd == "0630"] + lag_2q.loc[mmdd == "0630"] - lag_1y.loc[mmdd == "0630"]
    out.loc[mmdd == "0331"] = source.loc[mmdd == "0331"] + lag_1q.loc[mmdd == "0331"] - lag_1y.loc[mmdd == "0331"]
    out.columns.name = source.columns.name
    return out.reindex(index=ytd.index, columns=ytd.columns)


def _daily_history_by_biz(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex) and "biz_date" in df.index.names:
        out = df.sort_index().groupby(level="biz_date", sort=True).last()
    else:
        out = df.copy()
        out.index = pd.DatetimeIndex(pd.to_datetime(out.index), name="biz_date")
        out = out.groupby(level=0, sort=True).last()
    out.columns.name = df.columns.name
    return out.sort_index()


def _eps_history_from_np_shares(
    np_history: pd.DataFrame,
    shares_daily: pd.DataFrame,
    n: int,
    *,
    preserve_index: bool = False,
) -> pd.DataFrame:
    if np_history.empty or shares_daily.empty:
        return pd.DataFrame()
    report_index = pd.DatetimeIndex(pd.to_datetime(np_history.index), name="biz_date")
    shares = _daily_history_by_biz(shares_daily).reindex(columns=np_history.columns).sort_index()
    aligned_shares = shares.ffill().reindex(report_index, method="ffill")
    aligned_shares.index = np_history.index
    out = _safe_divide(np_history, aligned_shares)
    return _sparse_tail_by_column(out, n) if preserve_index else _compact_tail_by_column(out, n)


def _rolling_non_nan_mean_by_column(df: pd.DataFrame, window: int) -> pd.DataFrame:
    if df.empty:
        return df
    result = df.astype(float).rolling(int(window), min_periods=1).mean()
    result.columns.name = df.columns.name
    return result


def _legacy_surprise_q_yoy(values: pd.DataFrame) -> pd.Series:
    out = pd.Series(np.nan, index=values.columns, dtype=float)
    if values.empty or len(values) < 13:
        return out
    q = values.sort_index()
    yoy_delta = q - q.shift(4)
    lagged = pd.DataFrame(
        [yoy_delta.shift(i).iloc[-1] for i in range(1, 9)],
        index=range(1, 9),
        columns=q.columns,
        dtype=float,
    )
    valid = lagged.notna().sum() >= 6
    expected = lagged.mean(axis=0) + q.shift(4).iloc[-1]
    std = lagged.std(axis=0)
    result = (q.iloc[-1] - expected) / std
    return result.where(valid).replace([np.inf, -np.inf], np.nan)


def _legacy_surprise_yoy_change(values: pd.DataFrame) -> pd.Series:
    out = pd.Series(np.nan, index=values.columns, dtype=float)
    if values.empty or len(values) < 13:
        return out
    q = values.sort_index()
    yoy = _safe_divide(q - q.shift(4), q.shift(4).abs())
    yoy_qoq = yoy - yoy.shift(1)
    lagged = pd.DataFrame(
        [yoy_qoq.shift(i).iloc[-1] for i in range(1, 9)],
        index=range(1, 9),
        columns=q.columns,
        dtype=float,
    )
    valid = lagged.notna().sum() >= 6
    expected = lagged.mean(axis=0) + yoy.shift(1).iloc[-1]
    std = lagged.std(axis=0)
    result = (yoy.iloc[-1] - expected) / std
    return result.where(valid).replace([np.inf, -np.inf], np.nan)


def _safe_divide(numerator: pd.Series | pd.DataFrame, denominator: pd.Series | pd.DataFrame):
    out = numerator / denominator.where(denominator != 0)
    return out.replace([np.inf, -np.inf], np.nan)


def _rank_zscore(series: pd.Series) -> pd.Series:
    rank = series.rank()
    std = rank.std()
    if not np.isfinite(std) or std == 0:
        return pd.Series(np.nan, index=series.index, dtype=float)
    return (rank - rank.mean()) / std


def _zscore(series: pd.Series) -> pd.Series:
    std = series.std()
    if not np.isfinite(std) or std == 0:
        return pd.Series(np.nan, index=series.index, dtype=float)
    return (series - series.mean()) / std


def _ols_resid_with_intercept(y: pd.Series, x: pd.Series) -> pd.Series:
    common = y.index.intersection(x.index)
    out = pd.Series(np.nan, index=y.index.union(x.index), dtype=float)
    frame = pd.concat([y.loc[common], x.loc[common]], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if len(frame) < 3:
        return out
    yy = frame.iloc[:, 0].to_numpy(dtype=float)
    xx = frame.iloc[:, 1].to_numpy(dtype=float)
    design = np.column_stack([np.ones(len(frame)), xx])
    try:
        beta = np.linalg.lstsq(design, yy, rcond=None)[0]
    except np.linalg.LinAlgError:
        return out
    out.loc[frame.index] = yy - design @ beta
    return out


def _ols_resid_frame(y: pd.Series, x: pd.DataFrame) -> pd.Series:
    common = y.index.intersection(x.index)
    out = pd.Series(np.nan, index=y.index.union(x.index), dtype=float)
    frame = pd.concat([y.loc[common].rename("y"), x.loc[common]], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if len(frame) < 3:
        return out
    yy = frame["y"].to_numpy(dtype=float)
    design = np.column_stack([np.ones(len(frame)), frame.drop(columns=["y"]).to_numpy(dtype=float)])
    try:
        beta = np.linalg.lstsq(design, yy, rcond=None)[0]
    except np.linalg.LinAlgError:
        return out
    out.loc[frame.index] = yy - design @ beta
    return out


def _legacy_pb_roe2_resid(pb: pd.Series, roe: pd.Series, pe_history: pd.DataFrame, industry: pd.Series) -> pd.Series:
    base = pd.concat(
        [
            pb.rename("PB_MRQ"),
            roe.rename("ROE_Q"),
            industry.rename("ind"),
        ],
        axis=1,
    ).replace([np.inf, -np.inf], np.nan)
    base = base[(base["PB_MRQ"] > 0) & (base["ROE_Q"] > 0)].dropna(subset=["PB_MRQ", "ROE_Q"])
    out = pd.Series(np.nan, index=pb.index, dtype=float)
    if len(base) <= 1:
        return out

    pe = pe_history.reindex(columns=base.index).tail(250).replace([np.inf, -np.inf], np.nan).median()
    pe = pe.dropna()
    if not pe.empty:
        try:
            pe_bin = pd.qcut(pe, q=3, labels=["LOW", "MID", "HIGH"], duplicates="drop")
        except ValueError:
            pe_bin = pd.Series(index=pe.index, dtype=object)
        pe_bin = pe_bin.rename("pe")
        base = base.join(pe_bin, how="inner")
    base = base.dropna(subset=["ind"])
    if len(base) <= 1:
        return out

    y = np.log(base["PB_MRQ"].astype(float))
    dummy_source = base[["ind"]].copy()
    if "pe" in base.columns:
        dummy_source["pe"] = base["pe"].astype(str)
    dummies = pd.get_dummies(dummy_source, columns=list(dummy_source.columns), prefix=[c.upper() for c in dummy_source.columns], dtype=float)
    if not dummies.empty and len(base) > len(dummies.columns) + 2:
        x = pd.concat([base["ROE_Q"].astype(float).rename("ROE_Q"), dummies], axis=1)
        return _ols_resid_frame(y, x).reindex(out.index)
    return _ols_resid_with_intercept(y, base["ROE_Q"].astype(float)).reindex(out.index)


def _quarter_filter_mask(index: pd.Index, mode: str | None) -> np.ndarray:
    if not mode:
        return np.ones(len(index), dtype=bool)
    dates = pd.DatetimeIndex(pd.to_datetime(index))
    mmdd = dates.strftime("%m%d")
    if mode == "exclude_q1":
        return np.asarray(mmdd != "0331")
    if mode == "exclude_annual":
        return np.asarray(mmdd != "1231")
    return np.ones(len(index), dtype=bool)


def _history_measure_dense(values: pd.DataFrame, *, measure: str = "yoy") -> pd.DataFrame:
    if measure == "qoq_diff":
        return values - values.shift(1)
    if measure == "qoq_pct":
        return _safe_divide(values - values.shift(1), values.shift(1).abs())
    if measure == "yoy":
        return _safe_divide(values - values.shift(4), values.shift(4).abs())
    if measure == "yoy_diff":
        return values - values.shift(4)
    if measure == "qoq_yoy":
        yoy = _safe_divide(values - values.shift(4), values.shift(4).abs())
        return _safe_divide(yoy - yoy.shift(1), yoy.shift(1).abs())
    if measure == "qoq_diff_of_yoy":
        yoy = _safe_divide(values - values.shift(4), values.shift(4).abs())
        return yoy - yoy.shift(1)
    if measure == "qoq_pct_of_yoy":
        yoy = _safe_divide(values - values.shift(4), values.shift(4).abs())
        return _safe_divide(yoy - yoy.shift(1), yoy.shift(1).abs())
    if measure == "acceleration":
        yoy = _safe_divide(values - values.shift(4), values.shift(4).abs())
        return yoy - yoy.shift(1)
    if measure == "stdadj_acceleration":
        denom = _legacy_lag_bundle_stat(values, stat="std")
        egv = _safe_divide(values - values.shift(4), denom)
        return egv - egv.shift(1)
    if measure == "avgadj_acceleration":
        denom = _legacy_lag_bundle_stat(values, stat="mean")
        egv = _safe_divide(values - values.shift(4), denom)
        return egv - egv.shift(1)
    if measure == "stability_2y":
        yoy = _safe_divide(values - values.shift(4), values.shift(4).abs())
        return _safe_divide(yoy, yoy.rolling(8, min_periods=8).std())
    raise ValueError(f"unsupported history measure: {measure}")


def _quarter_end_rows(values: pd.DataFrame) -> pd.DataFrame:
    """仅保留季度末报告期行 (legacy 财报因子统一过滤 0331/0630/0930/1231)."""
    if values.empty or not isinstance(values.index, pd.DatetimeIndex):
        return values
    mmdd = values.index.strftime("%m%d")
    return values.loc[mmdd.isin(("0331", "0630", "0930", "1231"))]


def _report_period_lag_label(label, quarters: int):
    dt = pd.Timestamp(label)
    quarter_ends = ("0331", "0630", "0930", "1231")
    mmdd = dt.strftime("%m%d")
    if mmdd not in quarter_ends:
        return pd.NaT
    absolute_quarter = int(dt.year) * 4 + quarter_ends.index(mmdd)
    lagged = absolute_quarter - int(quarters)
    year = lagged // 4
    mmdd = quarter_ends[lagged % 4]
    return pd.Timestamp(f"{year}{mmdd}")


def _report_period_lag_frame(values: pd.DataFrame, quarters: int) -> pd.DataFrame:
    if values.empty:
        return values
    source = values.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=values.index.name)
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()
    lag_index = pd.DatetimeIndex(
        [_report_period_lag_label(x, quarters) for x in pd.DatetimeIndex(pd.to_datetime(values.index))],
        name=values.index.name,
    )
    out = source.reindex(lag_index)
    out.index = values.index
    return out.reindex(columns=values.columns)


def _legacy_lag_bundle_stat(
    values: pd.DataFrame,
    *,
    stat: str,
    min_count: int = 6,
    lags: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6, 7),
) -> pd.DataFrame:
    pieces = []
    if isinstance(values.index, pd.DatetimeIndex):
        for lag in lags:
            piece = values if lag == 0 else _report_period_lag_frame(values, lag)
            pieces.append(piece)
    else:
        for lag in lags:
            pieces.append(values.shift(lag))
    arr = np.stack([piece.to_numpy(dtype=float, copy=False) for piece in pieces], axis=0)
    count = np.isfinite(arr).sum(axis=0)
    if stat == "std":
        out = np.nanstd(arr, axis=0, ddof=1)
    elif stat == "mean":
        out = np.nanmean(arr, axis=0)
    else:
        raise ValueError(f"unsupported lag bundle stat: {stat}")
    out[count < int(min_count)] = np.nan
    result = pd.DataFrame(out, index=values.index, columns=values.columns, dtype=float)
    result.columns.name = values.columns.name
    return result


def _history_measure_report_period(values: pd.DataFrame, *, measure: str = "yoy") -> pd.DataFrame:
    lag_1q = _report_period_lag_frame(values, 1)
    lag_1y = _report_period_lag_frame(values, 4)
    if measure == "qoq_diff":
        return values - lag_1q
    if measure == "qoq_pct":
        return _safe_divide(values - lag_1q, lag_1q.abs())
    if measure == "yoy":
        return _safe_divide(values - lag_1y, lag_1y.abs())
    if measure == "yoy_diff":
        return values - lag_1y
    if measure == "qoq_yoy":
        yoy = _safe_divide(values - lag_1y, lag_1y.abs())
        prev_yoy = _report_period_lag_frame(yoy, 1)
        return _safe_divide(yoy - prev_yoy, prev_yoy.abs())
    if measure == "qoq_diff_of_yoy":
        yoy = _safe_divide(values - lag_1y, lag_1y.abs())
        return yoy - _report_period_lag_frame(yoy, 1)
    if measure == "qoq_pct_of_yoy":
        yoy = _safe_divide(values - lag_1y, lag_1y.abs())
        prev_yoy = _report_period_lag_frame(yoy, 1)
        return _safe_divide(yoy - prev_yoy, prev_yoy.abs())
    if measure == "acceleration":
        yoy = _safe_divide(values - lag_1y, lag_1y.abs())
        return yoy - _report_period_lag_frame(yoy, 1)
    if measure == "stdadj_acceleration":
        denom = _legacy_lag_bundle_stat(values, stat="std")
        egv = _safe_divide(values - lag_1y, denom)
        return egv - _report_period_lag_frame(egv, 1)
    if measure == "avgadj_acceleration":
        denom = _legacy_lag_bundle_stat(values, stat="mean")
        egv = _safe_divide(values - lag_1y, denom)
        return egv - _report_period_lag_frame(egv, 1)
    if measure == "stability_2y":
        yoy = _safe_divide(values - lag_1y, lag_1y.abs())
        return _safe_divide(yoy, yoy.rolling(8, min_periods=8).std())
    raise ValueError(f"unsupported history measure: {measure}")


def _history_measure(values: pd.DataFrame, *, measure: str = "yoy") -> pd.DataFrame:
    if values.empty:
        return values
    if not isinstance(values.index, pd.DatetimeIndex):
        return _history_measure_dense(values, measure=measure)
    return _history_measure_report_period(values.sort_index(), measure=measure).reindex(columns=values.columns)


def _latest_rank_stability(values: pd.DataFrame, *, lookback: int = 12) -> pd.Series:
    out = pd.Series(np.nan, index=values.columns, dtype=float)
    if values.empty:
        return out
    ranks = values.sort_index().rank(axis=1, pct=True)
    for col in ranks.columns:
        tail = ranks[col].dropna().iloc[-int(lookback):]
        if len(tail) < 2:
            continue
        std = tail.std()
        if not np.isfinite(std) or std == 0:
            continue
        out[col] = float(tail.mean() / std)
    return out.replace([np.inf, -np.inf], np.nan)


def _listed_dates_from_membership(data: dict, columns: pd.Index) -> pd.Series:
    membership = data.get(_M_ALL_MARKET_MEMBER)
    out = pd.Series(pd.NaT, index=columns, dtype="datetime64[ns]")
    if membership is None or membership.empty:
        return out
    frame = membership.reindex(columns=columns)
    idx = pd.DatetimeIndex(pd.to_datetime(frame.index))
    valid = frame.astype("float64").gt(0)
    for col in frame.columns:
        pos = np.flatnonzero(valid[col].to_numpy(dtype=bool, copy=False))
        if pos.size:
            out.at[col] = idx[pos[0]]
    return out


def _filter_history_after_listing(values: pd.DataFrame, data: dict) -> pd.DataFrame:
    if values.empty:
        return values
    listed_dates = _listed_dates_from_membership(data, values.columns)
    if listed_dates.isna().all():
        return values
    report_dates = pd.DatetimeIndex(pd.to_datetime(values.index))
    out = values.copy()
    for col, listed in listed_dates.dropna().items():
        if col in out.columns:
            out.loc[report_dates < listed, col] = np.nan
    return out


def _latest_filtered_history_value(values: pd.DataFrame, *, measure: str, quarter_filter: str | None = None) -> pd.Series:
    if values.empty:
        return pd.Series(np.nan, index=values.columns, dtype=float)
    measured = _history_measure(values, measure=measure)
    if quarter_filter and not isinstance(measured.index, pd.DatetimeIndex):
        measured = measured.loc[_quarter_filter_mask(measured.index, quarter_filter)]
    if measured.empty:
        return pd.Series(np.nan, index=values.columns, dtype=float)
    if quarter_filter and isinstance(measured.index, pd.DatetimeIndex):
        out = pd.Series(np.nan, index=measured.columns, dtype=float)
        filtered = measured.loc[_quarter_filter_mask(measured.index, quarter_filter)]
        for col in filtered.columns:
            s = filtered[col].dropna()
            if not s.empty:
                out[col] = s.iloc[-1]
        return out.replace([np.inf, -np.inf], np.nan)
    return _latest_event_value(measured).replace([np.inf, -np.inf], np.nan)


def _latest_value_on_anchor_date(anchor: pd.DataFrame, value: pd.DataFrame) -> pd.Series:
    out = pd.Series(np.nan, index=anchor.columns, dtype=float)
    aligned_value = value.reindex(index=anchor.index, columns=anchor.columns)
    for col in anchor.columns:
        observed = anchor[col].dropna()
        if observed.empty:
            continue
        latest_idx = observed.index[-1]
        try:
            out[col] = float(aligned_value.at[latest_idx, col])
        except Exception:
            out[col] = np.nan
    return out.replace([np.inf, -np.inf], np.nan)


def _legacy_monthly_anchor_join_ffill(anchor: pd.DataFrame, value: pd.DataFrame) -> pd.Series:
    columns = anchor.columns.union(value.columns)
    out = pd.Series(np.nan, index=columns, dtype=float)
    if anchor.empty or value.empty:
        return out
    anchor = anchor.reindex(columns=columns)
    value_on_anchor = value.reindex(index=anchor.index, columns=columns)
    idx = anchor.index
    if isinstance(idx, pd.MultiIndex) and "ann_date" in idx.names:
        event_dates = pd.DatetimeIndex(pd.to_datetime(idx.get_level_values("ann_date")))
    else:
        event_dates = pd.DatetimeIndex(pd.to_datetime(idx))
    months = event_dates.to_period("M")
    for col in columns:
        observed = anchor[col].notna().to_numpy(dtype=bool, copy=False)
        positions = np.flatnonzero(observed)
        if positions.size == 0:
            continue
        month_last_pos: dict[pd.Period, int] = {}
        for pos in positions:
            month_last_pos[months[pos]] = int(pos)
        latest_value = np.nan
        for pos in month_last_pos.values():
            val = value_on_anchor.iloc[pos][col]
            if pd.notna(val):
                latest_value = val
        out[col] = latest_value
    return out.replace([np.inf, -np.inf], np.nan)


def _report_period_pct_change_frame(values: pd.DataFrame, lag: int) -> pd.DataFrame:
    if values.empty or not isinstance(values.index, pd.DatetimeIndex):
        return pd.DataFrame(np.nan, index=values.index, columns=values.columns, dtype=float)
    lagged = _report_period_lag_frame(values, int(lag))
    return _safe_divide(values - lagged, lagged.abs())


def _trading_date_ns_from_frame(frame: pd.DataFrame | None) -> np.ndarray | None:
    if frame is None or frame.empty:
        return None
    idx = frame.index
    if isinstance(idx, pd.MultiIndex):
        level = "biz_date" if "biz_date" in idx.names else idx.names[-1]
        values = idx.get_level_values(level)
    else:
        values = idx
    dates = pd.DatetimeIndex(pd.to_datetime(values)).normalize()
    return np.unique(dates.asi8)


def _legacy_trade_ann_valid_mask_by_biz(source: pd.DataFrame, trading_dates_ns: np.ndarray | None) -> pd.DataFrame:
    if (
        trading_dates_ns is None
        or source.empty
        or not isinstance(source.index, pd.MultiIndex)
        or source.index.nlevels != 2
    ):
        return pd.DataFrame(True, index=source.index, columns=source.columns)

    ann_name, biz_name = source.index.names[:2]
    ann_ns = pd.DatetimeIndex(pd.to_datetime(source.index.get_level_values(ann_name))).normalize().asi8
    biz_ns = pd.DatetimeIndex(pd.to_datetime(source.index.get_level_values(biz_name))).normalize().asi8
    order = np.lexsort((ann_ns, biz_ns))
    ordered = source.iloc[order]
    ordered_ann_ns = ann_ns[order]
    ordered_biz_ns = biz_ns[order]
    unique_biz_ns, starts = np.unique(ordered_biz_ns, return_index=True)
    ends = np.r_[starts[1:], len(order)]
    out = np.zeros((len(unique_biz_ns), ordered.shape[1]), dtype=bool)
    for i, (start, end) in enumerate(zip(starts, ends, strict=True)):
        values = ordered.iloc[start:end].to_numpy(dtype=float, copy=False)
        valid = np.isfinite(values)
        has_value = valid.any(axis=0)
        if not bool(has_value.any()):
            continue
        last_pos = valid.shape[0] - 1 - np.argmax(valid[::-1], axis=0)
        selected_ann_ns = ordered_ann_ns[start + last_pos]
        out[i] = has_value & np.isin(selected_ann_ns, trading_dates_ns)
    index = pd.DatetimeIndex(unique_biz_ns, name="biz_date")
    return pd.DataFrame(out, index=index, columns=ordered.columns)


def _legacy_trade_ann_latest_value(
    measured: pd.DataFrame,
    source: pd.DataFrame,
    trading_frame: pd.DataFrame | None,
) -> pd.Series:
    trading_dates_ns = _trading_date_ns_from_frame(trading_frame)
    valid = _legacy_trade_ann_valid_mask_by_biz(source, trading_dates_ns)
    valid = valid.reindex(index=measured.index, columns=measured.columns).fillna(False)
    return _latest_event_value(measured.where(valid))


_REPORT_ALIGN_HISTORY_ROWS = 64


def _aligned_history_rows(formula: dict, n: int) -> int:
    return max(int(n), int(formula.get("align_history_rows", _REPORT_ALIGN_HISTORY_ROWS)))


def _complete_report_required(formula: dict) -> bool:
    return bool(formula.get("complete_report", True)) and not bool(formula.get("allow_partial_report", False))


def _required_terms_only(formula: dict) -> bool:
    if "required_terms_only" in formula:
        return bool(formula["required_terms_only"])
    return "fillna" in formula


def _merge_complete_mask(left: pd.DataFrame | None, right: pd.DataFrame) -> pd.DataFrame:
    mask = right.notna().astype(bool)
    if left is None:
        return mask
    left, mask = left.align(mask, join="outer", axis=0)
    left, mask = left.align(mask, join="outer", axis=1)
    left = left.fillna(False).astype(bool)
    mask = mask.fillna(False).astype(bool)
    return left & mask


def _apply_report_period_derivative(values: pd.DataFrame, suffix: str) -> pd.Series:
    out = pd.Series(np.nan, index=values.columns, dtype=float)
    if values.empty or not isinstance(values.index, pd.DatetimeIndex):
        return out
    def safe_scalar_div(numerator, denominator):
        if not np.isfinite(numerator) or not np.isfinite(denominator) or denominator == 0:
            return np.nan
        return float(numerator / denominator)

    for col in values.columns:
        s = values[col].dropna().sort_index()
        if s.empty:
            continue
        cur_date = s.index[-1]
        l1q_date = _report_period_lag_label(cur_date, 1)
        l1y_date = _report_period_lag_label(cur_date, 4)
        prev_yoy_base_date = _report_period_lag_label(cur_date, 5)
        if pd.isna(l1q_date) or pd.isna(l1y_date):
            continue
        cur = s.get(cur_date, np.nan)
        l1q = s.get(l1q_date, np.nan)
        l1y = s.get(l1y_date, np.nan)
        if suffix == "_YOY":
            out[col] = safe_scalar_div(cur - l1y, abs(l1y))
            continue
        if suffix == "_DELTA":
            out[col] = cur - l1y
            continue
        if suffix == "_QOQ":
            out[col] = safe_scalar_div(cur - l1q, abs(l1q))
            continue
        if suffix == "_DELTA_Q":
            out[col] = cur - l1q
            continue
        if pd.isna(prev_yoy_base_date):
            continue
        prev_yoy_base = s.get(prev_yoy_base_date, np.nan)
        yoy = safe_scalar_div(cur - l1y, abs(l1y))
        prev_yoy = safe_scalar_div(l1q - prev_yoy_base, abs(prev_yoy_base))
        if suffix == "_YOY_DELTA_Q":
            out[col] = yoy - prev_yoy
        elif suffix == "_YOY_QOQ":
            out[col] = safe_scalar_div(yoy - prev_yoy, abs(prev_yoy))
    return out.replace([np.inf, -np.inf], np.nan)


def _latest_by_biz(df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df.index, pd.MultiIndex) or "biz_date" not in df.index.names:
        return df.tail(1)
    return df.sort_index().groupby(level="biz_date", sort=True).last()


def _anchor_date_from_frame(anchor: pd.DataFrame | None) -> pd.Timestamp | None:
    if anchor is None or anchor.empty:
        return None
    idx = anchor.index
    if isinstance(idx, pd.MultiIndex):
        level = "biz_date" if "biz_date" in idx.names else idx.names[-1]
        values = idx.get_level_values(level)
    else:
        values = idx
    dates = pd.DatetimeIndex(pd.to_datetime(values, errors="coerce")).dropna()
    if dates.empty:
        return None
    return pd.Timestamp(dates.max()).normalize()


def _is_business_month_end(date: pd.Timestamp | None) -> bool:
    if date is None or pd.isna(date):
        return False
    date = pd.Timestamp(date).normalize()
    return date == (date + pd.offsets.BMonthEnd(0)).normalize()


def _legacy_monthly_forecast_rows(df: pd.DataFrame, anchor_date: pd.Timestamp | None) -> pd.DataFrame:
    if (
        anchor_date is None
        or not isinstance(df.index, pd.MultiIndex)
        or "ann_date" not in df.index.names
    ):
        return df
    ann = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values("ann_date"), errors="coerce"))
    row_month = ann.to_period("M")
    anchor_month = pd.Period(anchor_date, freq="M")
    keep = row_month < anchor_month
    if _is_business_month_end(anchor_date):
        keep = keep | (row_month == anchor_month)
    if not bool(np.any(keep)):
        return df.iloc[0:0]
    return df.loc[keep]


def _annual_report_seen_by_year(ann_source: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(ann_source.index, pd.MultiIndex) or "biz_date" not in ann_source.index.names:
        return pd.DataFrame(False, columns=ann_source.columns, index=pd.Index([], name="report_year"))
    biz = pd.to_datetime(ann_source.index.get_level_values("biz_date"))
    annual = ann_source.loc[biz.strftime("%m%d") == "1231"]
    if annual.empty:
        return pd.DataFrame(False, columns=ann_source.columns, index=pd.Index([], name="report_year"))
    years = pd.Index(pd.to_datetime(annual.index.get_level_values("biz_date")).year, name="report_year")
    seen = annual.notna().copy()
    seen.index = years
    return seen.groupby(level="report_year", sort=True).any()


def _take_forecast_yoy_by_fy(
    forecast: pd.DataFrame,
    forecast_type: pd.DataFrame,
    annual_ann_source: pd.DataFrame,
    anchor: pd.DataFrame | None = None,
    *,
    fy: int,
) -> pd.Series:
    anchor_date = _anchor_date_from_frame(anchor)
    forecast = _legacy_monthly_forecast_rows(forecast, anchor_date)
    forecast_type = _legacy_monthly_forecast_rows(forecast_type, anchor_date)
    latest = _latest_by_biz(forecast)
    if latest.empty:
        return pd.Series(np.nan, index=forecast.columns, dtype=float)
    latest_type = _latest_by_biz(forecast_type).reindex(index=latest.index, columns=latest.columns)
    report_years = pd.Index(pd.to_datetime(latest.index).year, name="report_year")
    latest.index = report_years
    latest_type.index = report_years

    seen = _annual_report_seen_by_year(annual_ann_source).reindex(columns=latest.columns, fill_value=False)
    ann_seen = seen.reindex(report_years, fill_value=False)
    pre_seen = seen.reindex(report_years - 1, fill_value=False)
    pre2_seen = seen.reindex(report_years - 2, fill_value=False)
    ann_seen.index = pre_seen.index = pre2_seen.index = report_years

    if int(fy) == 1:
        fy_mask = (~ann_seen) & pre_seen
    elif int(fy) == 2:
        fy_mask = (~ann_seen) & (~pre_seen) & pre2_seen
    else:
        raise ValueError(f"unsupported FY selector: {fy}")
    type_mask = latest_type.isin([1, 2])
    candidate = latest.where(fy_mask & type_mask)
    return candidate.bfill().iloc[0].reindex(forecast.columns)


def _limit_status_from_prices(
    close_raw: pd.DataFrame,
    limit_up: pd.DataFrame,
    limit_down: pd.DataFrame,
    *,
    eps: float = 1e-6,
) -> pd.DataFrame:
    status = pd.DataFrame(0.0, index=close_raw.index, columns=close_raw.columns)
    valid = close_raw.notna()
    up_hit = valid & limit_up.gt(0) & close_raw.sub(limit_up).abs().le(eps)
    down_hit = valid & limit_down.gt(0) & close_raw.sub(limit_down).abs().le(eps)
    status = status.mask(up_hit, 1.0).mask(down_hit, -1.0)
    return status.where(valid)


def _latest_event_value(values: pd.DataFrame) -> pd.Series:
    out = pd.Series(np.nan, index=values.columns, dtype=float)
    if values.empty:
        return out
    arr = values.to_numpy(dtype=float, copy=False)
    mask = np.isfinite(arr)
    has_value = mask.any(axis=0)
    if not bool(np.any(has_value)):
        return out
    last_pos = mask.shape[0] - 1 - np.argmax(mask[::-1], axis=0)
    col_pos = np.flatnonzero(has_value)
    out.iloc[col_pos] = arr[last_pos[col_pos], col_pos]
    return out


def _event_mask_on_trading_calendar(
    event_frame: pd.DataFrame,
    trading_index: pd.Index,
    columns: pd.Index,
) -> pd.DataFrame:
    out = pd.DataFrame(0.0, index=trading_index, columns=columns)
    if event_frame.empty:
        return out
    event = event_frame.reindex(columns=columns)
    if isinstance(event.index, pd.MultiIndex) and "ann_date" in event.index.names:
        ann_dates = pd.DatetimeIndex(pd.to_datetime(event.index.get_level_values("ann_date")))
    elif isinstance(event.index, pd.MultiIndex) and "biz_date" in event.index.names:
        ann_dates = pd.DatetimeIndex(pd.to_datetime(event.index.get_level_values("biz_date")))
    else:
        ann_dates = pd.DatetimeIndex(pd.to_datetime(event.index))
    if event.empty or len(ann_dates) == 0:
        return out
    event = event.copy()
    event.index = ann_dates
    event = event.groupby(level=0, sort=True).max()
    trading_labels = pd.Index(trading_index)
    trading_dates = pd.DatetimeIndex(pd.to_datetime(trading_labels))
    matched_dates = event.index.intersection(trading_dates)
    if matched_dates.empty:
        return out
    label_by_date = pd.Series(trading_labels.to_numpy(), index=trading_dates)
    mapped = event.loc[matched_dates].copy()
    mapped.index = label_by_date.loc[matched_dates].to_numpy()
    mapped = mapped.groupby(level=0, sort=True).max()
    return mapped.reindex(index=trading_labels, columns=columns).fillna(0.0)


def _history_for_formula(formula: dict, data: dict, n: int, *, preserve_index: bool = False) -> pd.DataFrame:
    kind = formula.get("kind", "placeholder")
    field = formula.get("field")
    if kind == "financial_ratio":
        align_n = _aligned_history_rows(formula, n)
        numerator = _history_for_formula(formula["numerator"], data, align_n, preserve_index=True)
        denominator = _history_for_formula(formula["denominator"], data, align_n, preserve_index=True)
        if numerator.empty or denominator.empty:
            return pd.DataFrame()
        numerator, denominator = numerator.align(denominator, join="outer", axis=0)
        numerator, denominator = numerator.align(denominator, join="outer", axis=1)
        if formula.get("denominator_positive"):
            denominator = denominator.where(denominator > 0)
        complete_mask = numerator.notna() & denominator.notna()
        out = _safe_divide(numerator, denominator) * float(formula.get("scale", 1.0))
        out = out.where(complete_mask)
        return _sparse_tail_by_column(out, n) if preserve_index else _compact_tail_by_column(out, n)
    if kind == "linear_combo":
        parts = []
        complete_mask = None
        align_n = _aligned_history_rows(formula, n)
        require_all_terms = _complete_report_required(formula)
        required_terms_only = _required_terms_only(formula)
        for term in formula.get("terms", ()):
            sub = _history_for_formula(term, data, align_n, preserve_index=True)
            term_required = bool(term.get("required") or (require_all_terms and not required_terms_only))
            if sub.empty and term_required:
                return pd.DataFrame()
            if not sub.empty:
                if term_required:
                    complete_mask = _merge_complete_mask(complete_mask, sub)
                parts.append(sub * float(term.get("weight", 1.0)))
        if not parts:
            return pd.DataFrame()
        out = parts[0].copy()
        for part in parts[1:]:
            out, part = out.align(part, join="outer", axis=0)
            out, part = out.align(part, join="outer", axis=1)
            out = out.add(part, fill_value=0.0)
        if "fillna" in formula:
            out = out.fillna(float(formula["fillna"]))
        if complete_mask is not None:
            out, complete_mask = out.align(complete_mask, join="outer", axis=0)
            out, complete_mask = out.align(complete_mask, join="outer", axis=1)
            out = out.where(complete_mask.fillna(False))
        return _sparse_tail_by_column(out, n) if preserve_index else _compact_tail_by_column(out, n)
    if kind == "linear_ratio":
        numerator_formula = {"kind": "linear_combo", "terms": formula["terms"]}
        if "numerator_fillna" in formula:
            numerator_formula["fillna"] = float(formula["numerator_fillna"])
        align_n = _aligned_history_rows(formula, n)
        numerator = _history_for_formula(
            numerator_formula,
            data,
            align_n,
            preserve_index=True,
        )
        denominator = _history_for_formula(formula["denominator"], data, align_n, preserve_index=True)
        if numerator.empty or denominator.empty:
            return pd.DataFrame()
        numerator, denominator = numerator.align(denominator, join="outer", axis=0)
        numerator, denominator = numerator.align(denominator, join="outer", axis=1)
        complete_mask = numerator.notna() & denominator.notna()
        out = _safe_divide(numerator, denominator)
        out = out.where(complete_mask)
        return _sparse_tail_by_column(out, n) if preserve_index else _compact_tail_by_column(out, n)
    if kind == "eps_from_np_shares":
        np_history = _history_for_formula(formula["np_source"], data, n, preserve_index=True)
        return _eps_history_from_np_shares(
            np_history,
            data[formula["shares_field"]],
            n,
            preserve_index=preserve_index,
        )
    if field is None:
        return pd.DataFrame()
    if kind in {"matrix", "pit_latest"}:
        if formula.get("preserve_pit_history"):
            return _pit_latest_history_by_biz(
                data[field],
                n,
                compact=not preserve_index,
                report_version=str(formula.get("report_version", "last")),
            )
        return _unique_values_for_formula(formula, data, n)
    if kind == "quarter_from_ytd":
        if formula.get("preserve_pit_history"):
            ytd = _pit_history_by_biz_frame(data[field], formula)
        else:
            ytd = data[field]
        quarter = _quarter_from_ytd_history(ytd)
        return _sparse_tail_by_column(quarter, n) if preserve_index else _compact_tail_by_column(quarter, n)
    if kind == "ttm_from_ytd":
        if formula.get("preserve_pit_history"):
            ytd = _pit_history_by_biz_frame(data[field], formula)
        else:
            ytd = data[field]
        ttm = _ttm_from_ytd_history(ytd)
        return _sparse_tail_by_column(ttm, n) if preserve_index else _compact_tail_by_column(ttm, n)
    if kind == "ttm_from_q":
        if formula.get("preserve_pit_history"):
            quarter = _pit_history_by_biz_frame(data[field], formula)
        else:
            quarter = data[field]
        ttm = quarter.sort_index().rolling(4, min_periods=4).sum()
        ttm.columns.name = quarter.columns.name
        return _sparse_tail_by_column(ttm, n) if preserve_index else _compact_tail_by_column(ttm, n)
    if kind == "balance_ttm_mean":
        if formula.get("preserve_pit_history"):
            latest = _pit_history_by_biz_frame(data[field], formula)
        else:
            latest = data[field]
        mean = _rolling_non_nan_mean_by_column(latest, int(formula.get("periods", 4)))
        return _sparse_tail_by_column(mean, n) if preserve_index else _compact_tail_by_column(mean, n)
    return pd.DataFrame()


def _unique_values_for_formula(formula: dict, data: dict, n: int) -> pd.DataFrame:
    field = formula["field"]
    if formula.get("preserve_pit_history"):
        return _pit_unique_tail_by_biz(data[field], n)
    return _unique_tail(data[field], n)


def _old_continuous_repeat_signed(values: pd.DataFrame) -> pd.Series:
    out = pd.Series(np.nan, index=values.columns, dtype=float)
    signs = np.sign(values.diff())
    return _old_continuous_repeat_from_signs(signs, out)


def _old_continuous_repeat_from_signs(signs: pd.DataFrame, out: pd.Series | None = None) -> pd.Series:
    if out is None:
        out = pd.Series(np.nan, index=signs.columns, dtype=float)
    for col in signs.columns:
        s = signs[col].dropna()
        if len(s) < 2 or s.iloc[-1] == 0:
            continue
        chg = s.diff().dropna()
        if chg.empty or chg.index[-1] != s.index[-1]:
            continue
        chg_point = chg.ne(0).astype(int)
        group_id = int(chg_point.cumsum().iloc[-1])
        run_len = int((chg_point.cumsum() == group_id).sum())
        out[col] = float(run_len * s.iloc[-1])
    return out


def _report_period_pct_change(values: pd.DataFrame, lag: int) -> pd.Series:
    if values.empty or not isinstance(values.index, pd.DatetimeIndex):
        return pd.Series(np.nan, index=values.columns, dtype=float)
    if lag == 1:
        return _apply_report_period_derivative(values, "_QOQ")
    if lag == 4:
        return _apply_report_period_derivative(values, "_YOY")
    lagged = _report_period_lag_frame(values, lag)
    return _safe_divide(values - lagged, lagged.abs()).pipe(_latest_event_value)


def _report_period_consecutive_change_count(values: pd.DataFrame) -> pd.Series:
    if values.empty or not isinstance(values.index, pd.DatetimeIndex):
        return pd.Series(np.nan, index=values.columns, dtype=float)
    lag_1q = _report_period_lag_frame(values, 1)
    qoq_sign = np.sign(values - lag_1q)
    return _old_continuous_repeat_from_signs(qoq_sign)


def _old_continuous_change_ratio(values: pd.DataFrame) -> pd.Series:
    out = pd.Series(np.nan, index=values.columns, dtype=float)
    signs = np.sign(values.diff())
    for col in values.columns:
        x = values[col].dropna()
        s = signs[col].loc[x.index].dropna()
        if len(s) < 2 or s.iloc[-1] == 0:
            continue
        chg = s.diff().dropna()
        if chg.empty or chg.index[-1] != s.index[-1]:
            continue
        chg_point = chg.ne(0).astype(int)
        group_id = int(chg_point.cumsum().iloc[-1])
        group_positions = chg_point.index[chg_point.cumsum() == group_id]
        first_pos = group_positions[0]
        loc = x.index.get_loc(first_pos)
        if not isinstance(loc, int) or loc == 0:
            continue
        initial = x.iloc[loc - 1]
        if initial == 0 or not np.isfinite(initial):
            continue
        out[col] = float((x.iloc[-1] - initial) / abs(initial))
    return out


def _old_continuous_change_ratio_frame(values: pd.DataFrame) -> pd.DataFrame:
    # 语义: 每列 dropna 后, 对原始行序 sign(diff) 在有效行上再 diff, 变化点切组;
    # 组内每行输出 (x - 组首前一原始行值) / |组首前一原始行值|.
    # numpy 向量化 (compact 重排 + maximum.accumulate 传播组首), 与逐列 groupby 版逐元素等价.
    # 算术保持输入 dtype (matrix 为 float32): 与 legacy pandas 逐列路径舍入一致, bit 级可比.
    arr = values.to_numpy(copy=False)
    if arr.dtype.kind != "f":
        arr = arr.astype(float)
    n, m = arr.shape if arr.ndim == 2 else (0, 0)
    out = np.full((n, m), np.nan)
    if n >= 3 and m > 0:
        valid = ~np.isnan(arr)
        cnt = valid.sum(axis=0)
        # compact: 每列有效行 stable 压顶, order[k, j] = 该列第 k 个有效值的原始行号
        order = np.argsort(~valid, axis=0, kind="stable")
        comp = np.take_along_axis(arr, order, axis=0)
        nan_row = np.full((1, m), np.nan, dtype=arr.dtype)
        sign = np.concatenate([nan_row, np.sign(arr[1:] - arr[:-1])], axis=0)
        lag = np.concatenate([nan_row, arr[:-1]], axis=0)
        comp_sign = np.take_along_axis(sign, order, axis=0)
        comp_lag = np.take_along_axis(lag, order, axis=0)
        chg = np.full((n, m), np.nan)
        chg[1:] = comp_sign[1:] - comp_sign[:-1]
        rows = np.arange(n)[:, None]
        member = ~np.isnan(chg) & (rows < cnt[None, :]) & (cnt[None, :] >= 3)
        head = member & ((chg != 0) | (np.cumsum(member, axis=0) == 1))
        head_row = np.maximum.accumulate(np.where(head, rows, -1), axis=0)
        initial = np.take_along_axis(comp_lag, np.maximum(head_row, 0), axis=0)
        ok = member & (head_row >= 0) & np.isfinite(initial) & (initial != 0)
        with np.errstate(invalid="ignore", divide="ignore"):
            ratio = np.where(ok, (comp - initial) / np.abs(initial), np.nan)
        ratio[~np.isfinite(ratio)] = np.nan
        np.put_along_axis(out, order, ratio, axis=0)
    return pd.DataFrame(out, index=values.index, columns=values.columns)


def _report_history_with_ann(fin_ytd: pd.DataFrame, column: str) -> pd.DataFrame:
    if not isinstance(fin_ytd.index, pd.MultiIndex) or fin_ytd.index.nlevels != 2:
        return pd.DataFrame(columns=["ann", "biz", "ytd", "q"])
    s = fin_ytd[column].dropna()
    if s.empty:
        return pd.DataFrame(columns=["ann", "biz", "ytd", "q"])
    ann_name, biz_name = fin_ytd.index.names[:2]
    ann = pd.DatetimeIndex(pd.to_datetime(s.index.get_level_values(ann_name)))
    biz = pd.DatetimeIndex(pd.to_datetime(s.index.get_level_values(biz_name)))
    mask = biz.strftime("%m%d").isin(_QUARTER_END_MONTHDAYS)
    if not bool(np.any(mask)):
        return pd.DataFrame(columns=["ann", "biz", "ytd", "q"])
    hist = pd.DataFrame(
        {
            "ann": ann[mask],
            "biz": biz[mask],
            "ytd": s.to_numpy(dtype=float, copy=False)[mask],
        }
    ).sort_values(["biz", "ann"])
    hist = hist.groupby("biz", sort=True).tail(1).sort_values("biz").reset_index(drop=True)
    prev_ytd = hist["ytd"].shift(1)
    prev_year = hist["biz"].shift(1).dt.year
    same_year = hist["biz"].dt.year.eq(prev_year)
    hist["q"] = hist["ytd"] - prev_ytd
    hist.loc[~same_year, "q"] = hist.loc[~same_year, "ytd"]
    return hist


def _forecast_events_for_column(forecast: pd.DataFrame, column: str) -> pd.DataFrame:
    if not isinstance(forecast.index, pd.MultiIndex) or forecast.index.nlevels != 2:
        return pd.DataFrame(columns=["ann", "biz", "forecast"])
    if column not in forecast.columns:
        return pd.DataFrame(columns=["ann", "biz", "forecast"])
    s = forecast[column].dropna()
    if s.empty:
        return pd.DataFrame(columns=["ann", "biz", "forecast"])
    ann_name, biz_name = forecast.index.names[:2]
    return pd.DataFrame(
        {
            "ann": pd.DatetimeIndex(pd.to_datetime(s.index.get_level_values(ann_name))),
            "biz": pd.DatetimeIndex(pd.to_datetime(s.index.get_level_values(biz_name))),
            "forecast": s.to_numpy(dtype=float, copy=False),
        }
    ).sort_values(["ann", "biz"])


def _lookup_report_value(hist: pd.DataFrame, biz_date: pd.Timestamp, field: str) -> float:
    matched = hist.loc[hist["biz"].eq(pd.Timestamp(biz_date)), field]
    if matched.empty:
        return float("nan")
    value = matched.iloc[-1]
    return float(value) if np.isfinite(value) else float("nan")


def _legacy_ueperc_from_forecast(
    forecast: pd.DataFrame,
    fin_ytd: pd.DataFrame,
    *,
    forecast_scale: float = 10000.0,
) -> pd.Series:
    out = pd.Series(np.nan, index=fin_ytd.columns, dtype=float)
    common_cols = pd.Index(fin_ytd.columns).intersection(forecast.columns)
    for col in common_cols:
        hist = _report_history_with_ann(fin_ytd, col)
        if len(hist) < 5:
            continue
        forecast_events = _forecast_events_for_column(forecast, col)
        if forecast_events.empty:
            continue
        value = np.nan
        for pos in range(len(hist) - 1, 0, -1):
            cur = hist.iloc[pos]
            prev = hist.iloc[pos - 1]
            report_year_end = pd.Timestamp(year=int(cur["biz"].year), month=12, day=31)
            candidates = forecast_events.loc[
                forecast_events["biz"].eq(report_year_end)
                & forecast_events["ann"].ge(prev["ann"])
                & forecast_events["ann"].lt(cur["ann"])
            ]
            if candidates.empty:
                continue
            forecast_np = float(candidates["forecast"].mean()) * forecast_scale
            if not np.isfinite(forecast_np):
                continue
            ly_same_q_biz = cur["biz"] - pd.DateOffset(years=1)
            ly_end_biz = pd.Timestamp(year=int(cur["biz"].year) - 1, month=12, day=31)
            ytd_ly = _lookup_report_value(hist, ly_same_q_biz, "ytd")
            ytd_ly_end = _lookup_report_value(hist, ly_end_biz, "ytd")
            q_ly = _lookup_report_value(hist, ly_same_q_biz, "q")
            if not all(np.isfinite(x) for x in (cur["q"], cur["ytd"], ytd_ly, ytd_ly_end, q_ly)):
                continue
            if cur["biz"].strftime("%m%d") == "1231":
                denominator = abs(ytd_ly_end)
                if denominator == 0:
                    continue
                forecast_yoy = (forecast_np - ytd_ly_end) / denominator
            else:
                real_remain_ly = ytd_ly_end - ytd_ly
                denominator = abs(real_remain_ly)
                if denominator == 0:
                    continue
                forecast_remain = forecast_np - float(cur["ytd"])
                forecast_yoy = (forecast_remain - real_remain_ly) / denominator
            forecast_np_q = abs(q_ly) * forecast_yoy + q_ly
            if forecast_np_q == 0 or not np.isfinite(forecast_np_q):
                continue
            value = (float(cur["q"]) - forecast_np_q) / abs(forecast_np_q)
            break
        out[col] = value
    return out.replace([np.inf, -np.inf], np.nan)


def _rq_sw1_index_code(value) -> str | None:
    if pd.isna(value):
        return None
    try:
        code = f"{int(float(value)):06d}.INDX"
    except (TypeError, ValueError, OverflowError):
        text = str(value).strip().upper()
        if text.endswith(".INDX"):
            return text
        if text.endswith(".0"):
            text = text[:-2]
        if text.isdigit():
            code = f"{int(text):06d}.INDX"
        else:
            return None
    return code


def _legacy_rank_weighted_industry_sum(
    score: pd.Series,
    industry_ret: pd.Series,
    *,
    top: bool,
    k: int,
) -> float:
    valid = score.dropna()
    if valid.empty:
        return float("nan")
    ranks = valid.rank(method="first", ascending=not top)
    picked = ranks[ranks <= k]
    if picked.empty:
        return float("nan")
    denominator = max(k - 1, 1)
    weights = 2.0 ** (-(picked - 1.0) / denominator)
    aligned_ret = industry_ret.reindex(picked.index)
    return float((weights * aligned_ret).sum(skipna=True))


def _legacy_rq_div_ratio(
    data: dict,
    *,
    dividend_amount_field: str | None = None,
    fillna: float | None = None,
    clip_lower: float | None = None,
) -> pd.Series:
    if dividend_amount_field:
        dividend_ttm = _last(data[dividend_amount_field])
    else:
        dividend_yield = _last(data[_M_DIVIDEND_YIELD])
        dividend_ttm = dividend_yield * _last(data[_M_MARKET_CAP])
    out = _safe_divide(dividend_ttm, _last(data[_M_FIN_NP_PARENT_TTM0]))
    if fillna is not None:
        out = out.fillna(float(fillna))
    if clip_lower is not None:
        out = out.clip(lower=float(clip_lower))
    return out


def _legacy_deducted_profit_ttm(data: dict) -> pd.Series:
    formula = {
        "kind": "ttm_from_ytd",
        "field": _M_FIN_IS_ALL_NET_PROFIT_DEDUCT,
        "preserve_pit_history": True,
        "report_version": "last",
    }
    history = _history_for_formula(formula, data, 1)
    if history.empty:
        return _nan_like(data)
    return history.iloc[-1]


def _calc_base(spec: dict, data: dict) -> pd.Series:
    formula = spec["formula"]
    kind = formula.get("kind", "placeholder")
    if kind == "placeholder":
        return _nan_like(data)
    if formula.get("status") != "replicable":
        return _nan_like(data)

    if kind == "matrix":
        out = _last(data[formula["field"]])
        if "fillna" in formula:
            out = out.fillna(float(formula["fillna"]))
        return out * float(formula.get("scale", 1.0))
    if kind == "forecast_yoy_by_fy":
        out = _take_forecast_yoy_by_fy(
            data[formula["field"]],
            data[formula["type_field"]],
            data[formula["ann_field"]],
            data.get(_M_CLOSE),
            fy=int(formula["fy"]),
        )
        return out * float(formula.get("scale", 1.0))
    if kind == "ueperc":
        return _legacy_ueperc_from_forecast(
            data[formula["forecast_field"]],
            data[formula["np_ytd_field"]],
            forecast_scale=float(formula.get("forecast_scale", 10000.0)),
        )
    if kind in {"pit_latest", "quarter_from_ytd", "ttm_from_ytd", "ttm_from_q", "balance_ttm_mean"}:
        history = _history_for_formula(formula, data, 1)
        if history.empty:
            return _nan_like(data)
        return history.iloc[-1] * float(formula.get("scale", 1.0))
    if kind in {"financial_ratio", "linear_ratio", "linear_combo"}:
        history = _history_for_formula(formula, data, 1)
        if history.empty:
            return _nan_like(data)
        return history.iloc[-1] * float(formula.get("scale", 1.0))
    if kind == "legacy_rq_div_ratio":
        return _legacy_rq_div_ratio(
            data,
            dividend_amount_field=formula.get("dividend_amount_field"),
            fillna=formula.get("fillna"),
            clip_lower=formula.get("clip_lower"),
        ) * float(formula.get("scale", 1.0))
    if kind == "legacy_deduct_ttm_over_mv":
        np_ttm = _legacy_deducted_profit_ttm(data)
        mv = _last(data[_M_WIND_VALINFO_S_VAL_MV])
        return _safe_divide(np_ttm, mv) * float(formula.get("scale", 1.0))
    if kind == "history_measure":
        source = formula["source"]
        lookback = int(formula.get("lookback", 16))
        values = _history_for_formula(source, data, lookback, preserve_index=True)
        return _latest_filtered_history_value(
            values,
            measure=formula.get("measure", "yoy"),
            quarter_filter=formula.get("quarter_filter"),
        ) * float(formula.get("scale", 1.0))
    if kind == "rank_stability_3y":
        source = formula["source"]
        lookback = int(formula.get("lookback", 12))
        values = _history_for_formula(source, data, lookback, preserve_index=True)
        if formula.get("legacy_listed_filter"):
            values = _filter_history_after_listing(values, data)
        return _latest_rank_stability(values, lookback=lookback) * float(formula.get("scale", 1.0))
    if kind == "history_surprise":
        source = formula["source"]
        values = _history_for_formula(source, data, int(formula.get("lookback", 16)))
        if formula.get("measure") == "yoy_change":
            return _legacy_surprise_yoy_change(values)
        return _legacy_surprise_q_yoy(values)
    if kind == "z_ols_resid":
        y_formula = {
            "kind": "pit_latest",
            "field": formula["y_field"],
            "preserve_pit_history": bool(formula.get("y_preserve_pit_history", False)),
        }
        x_formula = {
            "kind": "pit_latest",
            "field": formula["x_field"],
            "preserve_pit_history": bool(formula.get("x_preserve_pit_history", False)),
        }
        y_history = _history_for_formula(y_formula, data, 1)
        x_history = _history_for_formula(x_formula, data, 1)
        if y_history.empty or x_history.empty:
            return _nan_like(data)
        y = _zscore(y_history.iloc[-1])
        x = _zscore(x_history.iloc[-1])
        return _ols_resid_with_intercept(y, x)
    if kind == "legacy_deduct_ttm_ols":
        np_ttm = _legacy_deducted_profit_ttm(data)
        mv = _last(data[_M_WIND_VALINFO_S_VAL_MV])
        y = _zscore(np_ttm)
        x = _zscore(mv)
        return _ols_resid_with_intercept(y, x)
    if kind == "pb_roe_resid":
        pb = _last(data[_M_PB])
        roe_formula = {
            "kind": "financial_ratio",
            "numerator": _F_NP_LEGACY_Q,
            "denominator": _F_EQUITY_PARENT,
            "denominator_positive": True,
        }
        roe_hist = _history_for_formula(roe_formula, data, 1)
        if roe_hist.empty:
            return pd.Series(np.nan, index=pb.index, dtype=float)
        if formula.get("industry_pe_adjust"):
            pe_field = formula.get("pe_field", _M_PE)
            ind = data[_M_INDUSTRY_SW1].ffill().iloc[-1].reindex(pb.index)
            return _legacy_pb_roe2_resid(pb, roe_hist.iloc[-1], data[pe_field], ind)
        pb = np.log(pb.where(pb > 0))
        roe = _rank_zscore(roe_hist.iloc[-1])
        resid = _ols_resid_with_intercept(pb, roe)
        return resid
    if kind == "roe_protector":
        ni_ytd = _history_for_formula(_F_NP_LEGACY_YTD, data, 5)
        roe = _history_for_formula(_F_ROE_TTM, data, 1)
        div = _legacy_rq_div_ratio(data)
        if ni_ytd.empty or len(ni_ytd) < 5 or roe.empty:
            return pd.Series(np.nan, index=div.index, dtype=float)
        ni_yoy = _safe_divide(ni_ytd.iloc[-1] - ni_ytd.iloc[-5], ni_ytd.iloc[-5].abs())
        roe = roe.iloc[-1]
        return ni_yoy - roe * (1.0 - div)
    if kind == "fund_holding_change_value":
        values = _history_for_formula({"kind": "pit_latest", "field": _M_FUND_MKTCAP_CHG, "preserve_pit_history": True}, data, 1)
        if values.empty:
            return _nan_like(data)
        return values.iloc[-1].replace(0.0, np.nan)
    if kind == "qfii_holding":
        holding = _history_for_formula({"kind": "pit_latest", "field": _M_QFII_HOLDINGS_LEGACY, "preserve_pit_history": True}, data, 1)
        if holding.empty:
            return _nan_like(data)
        return holding.iloc[-1]
    if kind == "industry_combo":
        close = _traded_price_frame(data, _M_CLOSE)
        ret = close.pct_change(fill_method=None).tail(int(formula.get("window", 20)))
        ret = ret.where(ret != 0)
        volume = data[_M_VOLUME].tail(len(ret)).reindex(index=ret.index, columns=ret.columns)
        ind_field = formula.get("industry_field", _M_LEGACY_STATIC_INDUSTRY_SW1)
        ind = data[ind_field].ffill().iloc[-1].reindex(ret.columns)
        out = pd.Series(np.nan, index=ret.columns, dtype=float)
        if ret.empty:
            return out
        index_close = data[formula.get("industry_index_field", _M_RQ_INDEX_CLOSE)].ffill()
        index_ret = index_close.pct_change(fill_method=None).reindex(index=ret.index)
        mode = formula.get("mode", "icm")
        score_frame = ret if mode in {"icm", "icr"} else ret * volume
        count = ret.notna().sum()
        for col in ret.columns:
            if count.get(col, 0) < 15:
                continue
            industry_code = _rq_sw1_index_code(ind.get(col))
            if industry_code is None or industry_code not in index_ret.columns:
                continue
            s = score_frame[col].dropna()
            if s.empty:
                continue
            if mode in {"icm", "vicm"}:
                out[col] = _legacy_rank_weighted_industry_sum(
                    s,
                    index_ret[industry_code],
                    top=True,
                    k=5,
                )
            else:
                out[col] = _legacy_rank_weighted_industry_sum(
                    s,
                    index_ret[industry_code],
                    top=False,
                    k=15,
                )
        return out
    if kind == "industry_combo_cmc":
        industry_index_field = formula.get("industry_index_field", _M_RQ_INDEX_CLOSE)
        vicm = _calc_base({"formula": {"kind": "industry_combo", "mode": "vicm", "window": 20, "industry_index_field": industry_index_field, "status": "replicable"}}, data)
        vicr = _calc_base({"formula": {"kind": "industry_combo", "mode": "vicr", "window": 20, "industry_index_field": industry_index_field, "status": "replicable"}}, data)
        return vicm - vicr
    if kind == "ratio":
        numerator = _last(data[formula["numerator"]])
        denominator = _last(data[formula["denominator"]]).where(lambda x: x != 0)
        out = numerator / denominator
        out = out.replace([np.inf, -np.inf], np.nan)
        if "fillna" in formula:
            out = out.fillna(float(formula["fillna"]))
        if "clip_lower" in formula:
            out = out.clip(lower=float(formula["clip_lower"]))
        return out
    if kind == "advooper_pct":
        advance = _history_for_formula(formula["advance"], data, 1)
        contract = _history_for_formula(formula["contract"], data, 1)
        revenue = _history_for_formula(formula["revenue"], data, 1)
        if revenue.empty:
            return _nan_like(data)
        columns = revenue.columns
        advance_row = (
            advance.iloc[-1].reindex(columns).fillna(0.0)
            if not advance.empty
            else pd.Series(0.0, index=columns)
        )
        contract_row = (
            contract.iloc[-1].reindex(columns).fillna(0.0)
            if not contract.empty
            else pd.Series(0.0, index=columns)
        )
        denominator = revenue.iloc[-1].where(lambda x: x != 0)
        out = (advance_row + contract_row) / denominator
        return out.replace([np.inf, -np.inf], np.nan)
    if kind == "surprise_q_yoy":
        quarter = _history_for_formula(
            {
                "kind": "quarter_from_ytd",
                "field": formula["field"],
                "preserve_pit_history": True,
            },
            data,
            13,
        )
        if quarter.empty:
            return _nan_like(data)
        return _legacy_surprise_q_yoy(quarter)
    if kind == "legacy_log_ols_resid":
        y = _last(data[formula["y_field"]])
        x = _last(data[formula["x_field"]])
        return _legacy_log_ols_resid(y, x)
    if kind == "wind_rolling_legacy_forecast":
        return _legacy_monthly_anchor_join_ffill(
            data[formula["anchor_field"]],
            data[formula["value_field"]],
        )
    if kind == "inverse":
        base = _last(data[formula["field"]]).where(lambda x: x != 0)
        return 1.0 / base
    if kind == "rolling_mean":
        field = formula["field"]
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        x = data[field].tail(window)
        out = x.mean()
        out = out.where(_valid_count_mask(x, min_periods))
        return out * float(formula.get("scale", 1.0))
    if kind in {"legacy_circulation_share_turnover_mean", "legacy_total_share_turnover_mean"}:
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        if kind == "legacy_total_share_turnover_mean":
            x = _legacy_total_share_turnover_frame(data).tail(window)
        else:
            x = _legacy_circulation_share_turnover_frame(data).tail(window)
        out = x.mean()
        return out.where(_valid_count_mask(x, min_periods))
    if kind == "rolling_min":
        field = formula["field"]
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        x = data[field].tail(window)
        out = x.min()
        out = out.where(_valid_count_mask(x, min_periods))
        return out
    if kind == "return_std":
        close = _traded_price_frame(data, _M_CLOSE)
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        ret = close.pct_change(fill_method=None).tail(window)
        out = ret.std()
        return out.where(_valid_count_mask(ret, min_periods))
    if kind == "atr_mean":
        high = _traded_price_frame(data, _M_HIGH)
        low = _traded_price_frame(data, _M_LOW)
        close = _traded_price_frame(data, _M_CLOSE)
        last_close = close.shift(1)
        tr1 = ((high - low) / low).abs()
        tr2 = ((high - last_close) / last_close).abs()
        tr3 = ((last_close - low) / low).abs()
        tr = tr1.where((tr1 >= tr2) | ((tr1 + tr2).isnull()), 0) + tr2.where((tr1 < tr2) | ((tr1 + tr2).isnull()), 0)
        tr = tr.where((tr >= tr3) | ((tr + tr3).isnull()), 0) + tr3.where((tr < tr3) | ((tr + tr3).isnull()), 0)
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        tail = tr.tail(window)
        return tail.mean().where(_valid_count_mask(tail, min_periods))
    if kind == "max_turn5d_rank":
        field = formula["field"]
        window = int(formula["window"])
        rank_window = int(formula.get("rank_window", 5))
        min_periods = int(formula.get("min_periods", window))
        turnover = data[field].where(_traded_mask(data, data[field].index, data[field].columns))
        turn_rank = turnover.rolling(rank_window, min_periods=rank_window).mean().rank(axis=1, pct=True)
        out = turn_rank.tail(window).max()
        close_count = _traded_price_frame(data, _M_CLOSE).tail(window).notna().sum()
        return out.where(close_count >= min_periods)
    if kind in {"max_legacy_circulation_share_turn5d_rank", "max_legacy_total_share_turn5d_rank"}:
        window = int(formula["window"])
        rank_window = int(formula.get("rank_window", 5))
        history_window = int(formula.get("history_window", _LEGACY_TURN5D_RANK_HISTORY_WINDOW))
        history_start = pd.Timestamp(formula.get("history_start", _LEGACY_TURN5D_RANK_HISTORY_START))
        min_periods = int(formula.get("min_periods", window))
        if kind == "max_legacy_total_share_turn5d_rank":
            turnover = _legacy_total_share_turnover_frame(data)
        else:
            turnover = _legacy_circulation_share_turnover_frame(data)
        mask = _traded_mask(data, turnover.index, turnover.columns)
        market_cap = data.get(_M_MARKET_CAP)
        if market_cap is not None:
            mkt_mask = market_cap.gt(0).reindex(index=turnover.index, columns=turnover.columns).fillna(False)
            mask = mkt_mask if mask is None else (mask & mkt_mask)
        if mask is not None:
            turnover = turnover.where(mask)
        idx = pd.to_datetime(turnover.index)
        turnover = turnover.loc[idx >= history_start]
        turn5d = turnover.rolling(rank_window, min_periods=rank_window).mean()
        turn_rank = _tail_rolling_pct_rank_by_column(turn5d, window, history_window)
        out = turn_rank.tail(window).max()
        close_count = _traded_price_frame(data, _M_CLOSE).tail(window).notna().sum()
        return out.where(close_count >= min_periods)
    if kind == "pct_change":
        field = formula["field"]
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        x = _traded_price_frame(data, field) if field in {_M_CLOSE, _M_CLOSE_RAW, _M_OPEN, _M_HIGH, _M_LOW} else data[field].ffill()
        out = x.pct_change(window, fill_method=None).iloc[-1]
        out = out.where(_valid_count_mask(x.tail(window), min_periods))
        return out * float(formula.get("sign", 1.0))
    if kind == "umr":
        window = int(formula["window"])
        risk_window = int(formula.get("risk_window", 10))
        close = _traded_price_frame(data, _M_CLOSE)
        high = _traded_price_frame(data, _M_HIGH)
        low = _traded_price_frame(data, _M_LOW)
        last_close = close.shift(1)
        tr1 = ((high - low) / last_close).abs()
        tr2 = ((high - last_close) / last_close).abs()
        tr3 = ((last_close - low) / last_close).abs()
        tr = pd.DataFrame(
            np.fmax.reduce([tr1.to_numpy(dtype=float), tr2.to_numpy(dtype=float), tr3.to_numpy(dtype=float)]),
            index=tr1.index,
            columns=tr1.columns,
        )
        risk = tr.rolling(risk_window).mean() - tr
        ret = close.pct_change(fill_method=None)
        benchmark = data[formula["benchmark_field"]].ffill()
        benchmark_code = formula["benchmark_code"]
        benchmark_series = _column_by_code(benchmark, benchmark_code)
        if benchmark_series is None:
            return pd.Series(np.nan, index=close.columns, dtype=float)
        benchmark_ret = benchmark_series.pct_change(fill_method=None).reindex(ret.index)
        adjusted = ret.sub(benchmark_ret, axis=0) * risk
        tail = adjusted.tail(window)
        if len(tail) < window:
            return pd.Series(np.nan, index=close.columns, dtype=float)
        half_life = int(window / 2)
        weights = np.array(
            [2 ** (-(window - j) / half_life) for j in range(1, window + 1)],
            dtype=float,
        )
        weights /= weights.sum()
        return tail.mul(weights, axis=0).mean() * 100.0 * window
    if kind == "aog":
        close = _traded_price_frame(data, _M_CLOSE)
        open_ = _traded_price_frame(data, _M_OPEN)
        stock_gap = open_ / close.shift(1) - 1.0
        benchmark_open = data[formula["benchmark_open_field"]]
        benchmark_preclose = data[formula["benchmark_preclose_field"]]
        benchmark_code = formula["benchmark_code"]
        benchmark_open_series = _column_by_code(benchmark_open, benchmark_code)
        benchmark_preclose_series = _column_by_code(benchmark_preclose, benchmark_code)
        if benchmark_open_series is None or benchmark_preclose_series is None:
            return pd.Series(np.nan, index=stock_gap.columns, dtype=float)
        benchmark_gap = (
            benchmark_open_series / benchmark_preclose_series - 1.0
        ).reindex(stock_gap.index)
        excess_gap = stock_gap.sub(benchmark_gap, axis=0)
        events = pd.DataFrame(0.0, index=stock_gap.index, columns=stock_gap.columns)
        for field in formula["event_fields"]:
            events = events.add(
                _event_mask_on_trading_calendar(data[field], stock_gap.index, stock_gap.columns),
                fill_value=0.0,
            )
        event_values = excess_gap.where(events.gt(0.0))
        return _latest_event_value(event_values)
    if kind == "winrate":
        field = formula["field"]
        hold = int(formula["hold"])
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        x_raw = (
            _traded_price_frame(data, field)
            if field in {_M_CLOSE, _M_CLOSE_RAW, _M_OPEN, _M_HIGH, _M_LOW}
            else data[field]
        ).tail(window)
        x = x_raw.ffill()
        win_window = window - hold
        if len(x) < window or win_window <= 0:
            return pd.Series(np.nan, index=x.columns)
        entry = x.iloc[:win_window]
        exit_ = x.iloc[hold:hold + win_window]
        ret = exit_.to_numpy(dtype=float) / entry.to_numpy(dtype=float) - 1.0
        wins = pd.DataFrame(ret > 0, index=entry.index, columns=x.columns).where(np.isfinite(ret))
        out = wins.mean()
        price_count = x_raw.notna().sum()
        return out.where(price_count >= min_periods)
    if kind == "reverse_nonlimit_log":
        close_adj = _traded_price_frame(data, _M_CLOSE)
        close_raw = _traded_price_frame(data, _M_CLOSE_RAW)
        limit_up = data[_M_LIMIT_UP]
        limit_down = data[_M_LIMIT_DOWN]
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        ret = np.log(close_adj).diff()
        eps = float(formula.get("price_epsilon", 1e-6))
        limit_status = _limit_status_from_prices(close_raw, limit_up, limit_down, eps=eps)
        masked = ret.mask(limit_status.eq(1.0)).tail(window)
        out = masked.sum(min_count=min_periods) * -1.0
        return out.where(_valid_count_mask(masked, min_periods))
    if kind == "reverse_nonopenlimit_log":
        close_adj = _traded_price_frame(data, _M_CLOSE)
        open_adj = _traded_price_frame(data, _M_OPEN)
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        ret = np.log(close_adj).diff()
        open_ret = open_adj / close_adj.shift(1) - 1.0
        masked = ret.where(open_ret < 0.099).tail(window)
        out = masked.sum(min_count=min_periods) * -1.0
        return out.where(_valid_count_mask(masked, min_periods))
    if kind == "long_momentum":
        window = int(formula.get("window", 160))
        neutralize_window = int(formula.get("neutralize_window", 20))
        close = _traded_price_frame(data, _M_CLOSE)
        close_raw = _traded_price_frame(data, _M_CLOSE_RAW)
        high = _traded_price_frame(data, _M_HIGH)
        low = _traded_price_frame(data, _M_LOW)
        limit_up = data[_M_LIMIT_UP]
        limit_down = data[_M_LIMIT_DOWN]

        ret = close.pct_change(fill_method=None)
        amplitude = ((high - low) / close.shift(1)).replace(0.0, np.nan)
        limit_status = _limit_status_from_prices(close_raw, limit_up, limit_down)
        tradeable_mask = limit_status.fillna(0.0).ne(1.0)
        ret = ret.where(tradeable_mask).where(amplitude.notna())
        tail_ret = ret.tail(window)
        market_ret = tail_ret.mean(axis=1)
        excess_ret = tail_ret.sub(market_ret, axis=0)

        tail_amp = amplitude.tail(window)
        low_amp_mask = tail_amp.rank(pct=True).le(0.7)
        y = excess_ret.where(low_amp_mask).sum(min_count=1)
        x = close.pct_change(neutralize_window, fill_method=None).iloc[-1]
        frame = pd.concat([y.rename("y"), x.rename("x")], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
        out = pd.Series(np.nan, index=close.columns, dtype=float)
        if len(frame) < 3:
            return out
        xx = frame["x"].to_numpy(dtype=float)
        yy = frame["y"].to_numpy(dtype=float)
        design = np.column_stack([np.ones(len(frame)), xx])
        try:
            beta = np.linalg.lstsq(design, yy, rcond=None)[0]
        except np.linalg.LinAlgError:
            return out
        resid = yy - design @ beta
        out.loc[frame.index] = resid
        return out
    if kind == "ts_rank_inverse":
        field = formula["field"]
        window = int(formula["window"])
        min_periods = int(formula.get("min_periods", window))
        x = (1.0 / data[field].where(data[field] != 0)).tail(window)
        ranks = x.rank(axis=0, pct=True).iloc[-1]
        return ranks.where(_valid_count_mask(x, min_periods))
    if kind == "unique_pct_change":
        lag = int(formula["lag"])
        values = _unique_values_for_formula(formula, data, lag + 1)
        cur = values.iloc[-1]
        prev = values.iloc[-1 - lag]
        return (cur - prev) / prev.abs()
    if kind == "report_period_pct_change":
        lag = int(formula["lag"])
        source_formula = {**formula, "kind": "pit_latest"}
        values = _history_for_formula(source_formula, data, max(lag + 2, 10), preserve_index=True)
        if formula.get("legacy_trade_ann_select"):
            measured = _report_period_pct_change_frame(values, lag)
            return _legacy_trade_ann_latest_value(
                measured,
                data[formula["field"]],
                data.get(_M_CLOSE),
            )
        return _report_period_pct_change(values, lag)
    if kind == "pit_consecutive_change_count":
        values = _unique_values_for_formula(formula, data, int(formula.get("tail", 20)))
        return _old_continuous_repeat_signed(values)
    if kind == "pit_consecutive_change_ratio":
        values = _unique_values_for_formula(formula, data, int(formula.get("tail", 20)))
        return _old_continuous_change_ratio(values)
    if kind == "report_period_consecutive_change_count":
        source_formula = {**formula, "kind": "pit_latest"}
        values = _history_for_formula(source_formula, data, int(formula.get("tail", 20)), preserve_index=True)
        return _report_period_consecutive_change_count(values)
    if kind == "report_period_consecutive_change_ratio":
        source_formula = {**formula, "kind": "pit_latest"}
        # legacy continuous_change() 仅在季度末报告期序列上算; 非季度末临时披露
        # (如股东大会披露的任意 end_date) 会污染 diff 链, tail 抬到 28 抵消过滤损耗
        values = _history_for_formula(source_formula, data, int(formula.get("tail", 28)), preserve_index=True)
        values = _quarter_end_rows(values)
        if formula.get("legacy_trade_ann_select"):
            measured = _old_continuous_change_ratio_frame(values)
            return _legacy_trade_ann_latest_value(
                measured,
                data[formula["field"]],
                data.get(_M_CLOSE),
            )
        return _old_continuous_change_ratio(values)
    raise ValueError(f"unsupported legacy formula kind: {kind}")


def _apply_derivative(base: pd.Series, spec: dict, data: dict) -> pd.Series:
    suffix = spec["suffix"]
    if not suffix:
        return base
    formula = spec["formula"]
    if formula.get("status") != "replicable":
        return _nan_like(data)
    values = _history_for_formula(formula, data, 10, preserve_index=True)
    if isinstance(values.index, pd.DatetimeIndex):
        return _apply_report_period_derivative(values, suffix)
    values = _history_for_formula(formula, data, 6)
    if values.empty or len(values) < 6:
        return _nan_like(data)
    cur = values.iloc[-1]
    l1q = values.iloc[-2]
    l1y = values.iloc[-5]
    yoy = (cur - l1y) / l1y.abs()
    prev_yoy = (l1q - values.iloc[-6]) / values.iloc[-6].abs()
    if suffix == "_YOY":
        return yoy
    if suffix == "_DELTA":
        return cur - l1y
    if suffix == "_QOQ":
        return (cur - l1q) / l1q.abs()
    if suffix == "_DELTA_Q":
        return cur - l1q
    if suffix == "_YOY_DELTA_Q":
        return yoy - prev_yoy
    if suffix == "_YOY_QOQ":
        return (yoy - prev_yoy) / prev_yoy.abs()
    return _nan_like(data)


def _dependency_fields_from_formula(formula: dict, *, window: int | None = None) -> list[Dependency]:
    kind = formula.get("kind", "placeholder")
    deps: list[Dependency] = []
    field = formula.get("field")
    if field:
        deps.append(
            Dependency(
                field,
                window=int(window or formula.get("window", 1)),
                sparse_ffill=bool(formula.get("sparse_ffill", False)),
                preserve_pit_history=bool(
                    formula.get("dependency_preserve_pit_history", formula.get("preserve_pit_history", False))
                ),
            )
        )
    if kind == "financial_ratio":
        deps.extend(_dependency_fields_from_formula(formula["numerator"], window=window or formula.get("window")))
        deps.extend(_dependency_fields_from_formula(formula["denominator"], window=window or formula.get("window")))
    if kind == "linear_combo":
        for term in formula.get("terms", ()):
            deps.extend(_dependency_fields_from_formula(term, window=window or formula.get("window")))
    if kind == "linear_ratio":
        for term in formula.get("terms", ()):
            deps.extend(_dependency_fields_from_formula(term, window=window or formula.get("window")))
        deps.extend(_dependency_fields_from_formula(formula["denominator"], window=window or formula.get("window")))
    if kind == "advooper_pct":
        deps.extend(_dependency_fields_from_formula(formula["advance"], window=window or formula.get("window")))
        deps.extend(_dependency_fields_from_formula(formula["contract"], window=window or formula.get("window")))
        deps.extend(_dependency_fields_from_formula(formula["revenue"], window=window or formula.get("window")))
    if kind == "eps_from_np_shares":
        deps.extend(_dependency_fields_from_formula(formula["np_source"], window=window or formula.get("window")))
        deps.append(
            Dependency(
                formula["shares_field"],
                window=int(window or formula.get("shares_window", formula.get("window", 1800))),
            )
        )
    if kind in {"history_measure", "history_surprise", "rank_stability_3y"}:
        deps.extend(_dependency_fields_from_formula(formula["source"], window=int(formula.get("window", formula.get("lookback", 16) * 130))))
        if kind == "rank_stability_3y" and formula.get("legacy_listed_filter"):
            deps.append(Dependency(_M_ALL_MARKET_MEMBER, window=int(formula.get("window", 1800))))
    return deps


def _dedupe_dependencies(deps: list[Dependency]) -> tuple[Dependency, ...]:
    by_field: dict[str, Dependency] = {}
    for dep in deps:
        old = by_field.get(dep.field)
        if old is None or int(dep.window) > int(old.window):
            by_field[dep.field] = dep
    return tuple(by_field.values())


def _dependencies_for(formula: dict) -> tuple[Dependency, ...]:
    kind = formula.get("kind", "placeholder")
    if kind == "placeholder":
        return (Dependency(_M_CLOSE, window=1),)
    if kind in {"financial_ratio", "linear_combo", "linear_ratio", "eps_from_np_shares", "history_measure", "history_surprise", "rank_stability_3y"}:
        return _dedupe_dependencies(_dependency_fields_from_formula(formula, window=int(formula.get("window", 1800))))
    if kind in {
        "matrix",
        "pit_latest",
        "quarter_from_ytd",
        "ttm_from_ytd",
        "ttm_from_q",
        "balance_ttm_mean",
        "inverse",
        "rolling_mean",
        "rolling_min",
        "ts_rank_inverse",
        "unique_pct_change",
        "pit_consecutive_change_count",
        "pit_consecutive_change_ratio",
        "report_period_pct_change",
        "report_period_consecutive_change_count",
        "report_period_consecutive_change_ratio",
    }:
        deps = [
            Dependency(
                formula["field"],
                window=int(formula.get("window", 1)),
                sparse_ffill=bool(formula.get("sparse_ffill", False)),
                preserve_pit_history=bool(
                    formula.get("dependency_preserve_pit_history", formula.get("preserve_pit_history", False))
                ),
            )
        ]
        if formula.get("legacy_trade_ann_select"):
            deps.append(Dependency(_M_CLOSE, window=int(formula.get("window", 1))))
        return tuple(deps)
    if kind == "forecast_yoy_by_fy":
        return (
            Dependency(formula["field"], window=int(formula.get("window", 760)), preserve_pit_history=True),
            Dependency(formula["type_field"], window=int(formula.get("window", 760)), preserve_pit_history=True),
            Dependency(formula["ann_field"], window=int(formula.get("ann_window", 1400)), preserve_pit_history=True),
            Dependency(_M_CLOSE, window=1),
        )
    if kind == "ueperc":
        return (
            Dependency(formula["forecast_field"], window=int(formula.get("forecast_window", 760)), preserve_pit_history=True),
            Dependency(formula["np_ytd_field"], window=int(formula.get("window", 1800)), preserve_pit_history=True),
        )
    if kind == "pct_change":
        deps = [Dependency(formula["field"], window=int(formula["window"]) + 1, sparse_ffill=bool(formula.get("sparse_ffill", False)))]
        if formula["field"] in {_M_CLOSE, _M_CLOSE_RAW, _M_OPEN, _M_HIGH, _M_LOW}:
            deps.append(Dependency(_M_AMOUNT, window=int(formula["window"]) + 1))
        return tuple(deps)
    if kind == "umr":
        window = int(formula["window"]) + int(formula.get("risk_window", 10))
        return (
            Dependency(_M_CLOSE, window=window),
            Dependency(_M_HIGH, window=window),
            Dependency(_M_LOW, window=window),
            Dependency(_M_AMOUNT, window=window),
            Dependency(formula["benchmark_field"], window=window, preserve_columns=True),
        )
    if kind == "aog":
        window = int(formula.get("window", 520)) + 1
        return (
            Dependency(_M_CLOSE, window=window),
            Dependency(_M_OPEN, window=window),
            Dependency(_M_AMOUNT, window=window),
            Dependency(formula["benchmark_open_field"], window=window, preserve_columns=True),
            Dependency(formula["benchmark_preclose_field"], window=window, preserve_columns=True),
            *(
                Dependency(field, window=window, preserve_pit_history=True)
                for field in formula["event_fields"]
            ),
        )
    if kind == "ratio":
        return (
            Dependency(formula["numerator"], window=int(formula.get("window", 1)), sparse_ffill=bool(formula.get("numerator_sparse_ffill", False))),
            Dependency(formula["denominator"], window=int(formula.get("window", 1)), sparse_ffill=bool(formula.get("denominator_sparse_ffill", False))),
        )
    if kind == "legacy_rq_div_ratio":
        deps = [
            Dependency(_M_FIN_NP_PARENT_TTM0, window=int(formula.get("window", 1))),
        ]
        dividend_amount_field = formula.get("dividend_amount_field")
        if dividend_amount_field:
            deps.append(Dependency(dividend_amount_field, window=int(formula.get("window", 1))))
        else:
            deps.extend(
                [
                    Dependency(_M_DIVIDEND_YIELD, window=int(formula.get("window", 1))),
                    Dependency(_M_MARKET_CAP, window=int(formula.get("window", 1))),
                ]
            )
        return tuple(deps)
    if kind in {"legacy_deduct_ttm_over_mv", "legacy_deduct_ttm_ols"}:
        return (
            Dependency(_M_FIN_IS_ALL_NET_PROFIT_DEDUCT, window=int(formula.get("y_window", 1800)), preserve_pit_history=True),
            Dependency(_M_WIND_VALINFO_S_VAL_MV, window=int(formula.get("x_window", 1))),
        )
    if kind == "advooper_pct":
        return _dedupe_dependencies(_dependency_fields_from_formula(formula, window=int(formula.get("window", 1800))))
    if kind == "surprise_q_yoy":
        return (
            Dependency(formula["field"], window=int(formula.get("window", 1800)), preserve_pit_history=True),
        )
    if kind == "legacy_log_ols_resid":
        return (
            Dependency(formula["y_field"], window=int(formula.get("y_window", 1)), sparse_ffill=bool(formula.get("y_sparse_ffill", False))),
            Dependency(formula["x_field"], window=int(formula.get("x_window", 1)), sparse_ffill=bool(formula.get("x_sparse_ffill", False))),
        )
    if kind == "z_ols_resid":
        return (
            Dependency(formula["y_field"], window=int(formula.get("y_window", 1)), sparse_ffill=bool(formula.get("y_sparse_ffill", False)), preserve_pit_history=bool(formula.get("y_preserve_pit_history", False))),
            Dependency(formula["x_field"], window=int(formula.get("x_window", 1)), sparse_ffill=bool(formula.get("x_sparse_ffill", False)), preserve_pit_history=bool(formula.get("x_preserve_pit_history", False))),
        )
    if kind == "pb_roe_resid":
        pe_window = 250 if formula.get("industry_pe_adjust") else 1
        pe_field = formula.get("pe_field", _M_PE)
        return (
            Dependency(_M_PB, window=1),
            Dependency(pe_field, window=pe_window),
            Dependency(_M_INDUSTRY_SW1, window=260, sparse_ffill=True),
            Dependency(_M_FIN_IS_ALL_NET_PROFIT_PARENT, window=1800, preserve_pit_history=True),
            Dependency(_M_FIN_IS_ALL_NON_RECURRING_PNL, window=1800, preserve_pit_history=True),
            Dependency(_M_FIN_BS_ALL_EQUITY_PARENT, window=1800, preserve_pit_history=True),
        )
    if kind == "roe_protector":
        return _dedupe_dependencies(
            [
                *_dependency_fields_from_formula(_F_NP_LEGACY_YTD, window=1800),
                *_dependency_fields_from_formula(_F_ROE_TTM, window=1800),
                Dependency(_M_DIVIDEND_YIELD, window=1),
                Dependency(_M_MARKET_CAP, window=1),
                Dependency(_M_FIN_NP_PARENT_TTM0, window=1),
            ]
        )
    if kind == "fund_holding_change_value":
        return (
            Dependency(_M_CLOSE, window=1),
            Dependency(_M_FUND_MKTCAP_CHG, window=1400, preserve_pit_history=True),
        )
    if kind == "qfii_holding":
        return (
            Dependency(_M_QFII_HOLDINGS_LEGACY, window=1400, preserve_pit_history=True),
        )
    if kind in {"industry_combo", "industry_combo_cmc"}:
        window = int(formula.get("window", 20)) + 1
        return (
            Dependency(_M_CLOSE, window=window),
            Dependency(_M_VOLUME, window=window),
            Dependency(_M_AMOUNT, window=window),
            Dependency(formula.get("industry_field", _M_LEGACY_STATIC_INDUSTRY_SW1), window=window),
            Dependency(formula.get("industry_index_field", _M_RQ_INDEX_CLOSE), window=window, preserve_columns=True),
        )
    if kind == "wind_rolling_legacy_forecast":
        window = int(formula.get("window", 760))
        fields = list(dict.fromkeys([formula["anchor_field"], formula["value_field"]]))
        return tuple(
            Dependency(field, window=window, preserve_pit_history=True)
            for field in fields
        )
    if kind == "return_std":
        window = int(formula["window"]) + 1
        return (
            Dependency(_M_CLOSE, window=window),
            Dependency(_M_AMOUNT, window=window),
        )
    if kind == "atr_mean":
        window = int(formula["window"]) + 1
        return (
            Dependency(_M_CLOSE, window=window),
            Dependency(_M_HIGH, window=window),
            Dependency(_M_LOW, window=window),
            Dependency(_M_AMOUNT, window=window),
        )
    if kind == "max_turn5d_rank":
        window = int(formula["window"]) + int(formula.get("rank_window", 5)) - 1
        return (
            Dependency(formula["field"], window=window),
            Dependency(_M_CLOSE, window=int(formula["window"])),
            Dependency(_M_AMOUNT, window=int(formula["window"])),
        )
    if kind in {"legacy_circulation_share_turnover_mean", "legacy_total_share_turnover_mean"}:
        window = int(formula["window"])
        shares_field = _M_SHARES_TOTAL if kind == "legacy_total_share_turnover_mean" else _M_SHARES_CIRCULATION_A
        return (
            Dependency(_M_VOLUME, window=window),
            Dependency(shares_field, window=window),
        )
    if kind in {"max_legacy_circulation_share_turn5d_rank", "max_legacy_total_share_turn5d_rank"}:
        window = (
            int(formula.get("history_window", _LEGACY_TURN5D_RANK_HISTORY_WINDOW))
            + int(formula["window"])
            + int(formula.get("rank_window", 5))
            - 2
        )
        shares_field = _M_SHARES_TOTAL if kind == "max_legacy_total_share_turn5d_rank" else _M_SHARES_CIRCULATION_A
        return (
            Dependency(_M_VOLUME, window=window),
            Dependency(shares_field, window=window),
            Dependency(_M_AMOUNT, window=window),
            Dependency(_M_MARKET_CAP, window=window),
            Dependency(_M_CLOSE, window=int(formula["window"])),
        )
    if kind == "winrate":
        deps = [Dependency(formula["field"], window=int(formula["window"]))]
        if formula["field"] in {_M_CLOSE, _M_CLOSE_RAW, _M_OPEN, _M_HIGH, _M_LOW}:
            deps.append(Dependency(_M_AMOUNT, window=int(formula["window"])))
        return tuple(deps)
    if kind == "reverse_nonlimit_log":
        window = int(formula["window"]) + 1
        return (
            Dependency(_M_CLOSE, window=window),
            Dependency(_M_CLOSE_RAW, window=window),
            Dependency(_M_LIMIT_UP, window=window),
            Dependency(_M_LIMIT_DOWN, window=window),
            Dependency(_M_AMOUNT, window=window),
        )
    if kind == "reverse_nonopenlimit_log":
        window = int(formula["window"]) + 1
        return (
            Dependency(_M_CLOSE, window=window),
            Dependency(_M_OPEN, window=window),
            Dependency(_M_AMOUNT, window=window),
        )
    if kind == "long_momentum":
        window = int(formula.get("window", 160)) + 1
        return (
            Dependency(_M_CLOSE, window=window),
            Dependency(_M_CLOSE_RAW, window=window),
            Dependency(_M_HIGH, window=window),
            Dependency(_M_LOW, window=window),
            Dependency(_M_LIMIT_UP, window=window),
            Dependency(_M_LIMIT_DOWN, window=window),
            Dependency(_M_AMOUNT, window=window),
        )
    return (Dependency(_M_CLOSE, window=1),)


def _make_calc(spec: dict):
    def calc(self, data: dict, *, data_meta=None) -> pd.Series:
        base = _calc_base(spec, data)
        out = _apply_derivative(base, spec, data)
        out.name = self.factor_code
        return out.replace([np.inf, -np.inf], np.nan)

    return calc


def _build_specs() -> list[dict]:
    specs = []
    for row in _parse_methods():
        base_code = row["base_code"]
        formula = dict(_FORMULA_OVERRIDES.get(base_code, {}))
        if not formula:
            formula = {
                "kind": "placeholder",
                "status": "needs_data",
                "reason": _A_NEEDS_DATA_REASON,
            }
        outputs = _DERIVATIVE_SUFFIXES if row["output_kind"] == "derivative" else ("",)
        for suffix in outputs:
            code = f"{base_code}{suffix}"
            item_formula = dict(formula)
            item_suffix = suffix
            output_formula = _FORMULA_OVERRIDES.get(code)
            if output_formula:
                item_formula = dict(output_formula)
                item_suffix = ""
            if suffix and formula.get("status") != "replicable":
                item_formula["status"] = formula.get("status", "needs_data")
            specs.append({
                **row,
                "factor_code": code,
                "suffix": item_suffix,
                "factor_name": row["factor_name"] + suffix,
                "formula": item_formula,
            })
    return specs


for _spec in _build_specs():
    _formula = _spec["formula"]
    _status = _formula.get("status", "unreplicable")
    _reason = _formula.get("reason", "")
    _attrs = {
        "__module__": __name__,
        "__doc__": f"{_spec['factor_name']} — legacy SINGLE_FACTORS_DAILY line {_spec['line']}",
        "factor_code": _spec["factor_code"],
        "factor_name": _spec["factor_name"],
        "author": "panyue",
        "version": "0.1.0",
        "category": _STYLE_MAP.get(_spec["legacy_category"], "other"),
        "market": "CN_STOCK",
        "frequency": "D",
        "origin": "matrix_derived",
        "description": _spec["description"],
        "legacy_source": "logs/code/SINGLE_FACTORS_DAILY.py",
        "legacy_method": _spec["method"],
        "legacy_line": _spec["line"],
        "legacy_output_suffix": _spec["suffix"],
        "replication_status": _status,
        "unreplicable_reason": _reason,
        "dependencies": _dependencies_for(_formula),
        "post_processing": (
            _LEGACY_MKT_CAP_POST_PROCESSING
            if _spec["factor_code"] == "MKT_CAP"
            else _LEGACY_POST_PROCESSING
        ),
        "calc": _make_calc(_spec),
    }
    globals()[_spec["factor_code"]] = type(_spec["factor_code"], (BaseFactor,), _attrs)


del _spec, _formula, _status, _reason, _attrs
