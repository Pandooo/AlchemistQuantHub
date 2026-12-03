"""
tonglian_factors — 通联因子复现批次 (FAA 脚本同一批): 34 个因子
  · L2 尾盘小单 3 个: L2_TAIL_LCVOLES1 (主) / L2_TAIL_HCVOLES2 / L2_TAIL_LCPES (SPEC §1-§10)
  · H2L 分钟派生 31 个 (原 35 个, 3 组完全重复去掉 4 个, SPEC §11.7): 通联 DER 日频指标的 20 日滚动均值 / 标准差 (SPEC §11, 文件末段)
SPEC: factor/panyue/tonglian_factors/SPEC.md (v0.3.0)

Artifact commands: None (非模型类因子)

复现对象: 内部 FAA standalone 脚本 (通联 L2 因子 LCVOLES1 / HCVOLES2 / LCPES 的复现), 21 机中间层不可达,
数据走 NAS 成交配对本地重算 (用户 2026-11-21 裁定)。

分工 (SPEC 架构依据):
  第一层 raw ``cn_eq_stock_l2_tail_taker`` (管线 data/pipeline/sources/ugreen/l2_tail_small_order, taker-* 命令; SPEC 0.3.0) 把尾盘逐笔成交
  按 方向 × 主动方 × 相对收盘价 × 时段 × 单笔金额档 计数; matrix 层 ``matrix/ugreen/l2_tail_small_order.py`` 汇总成 6 个日频中间量
  (小单 = 单笔成交额 < 2 万, 只算主动方)。本文件每个类只做中间量的比值, 单日原始值, 不平滑、不标准化 (📖 脚本 IS_RAW=True)。

★ 方向 (SPEC §4.5): 因子值按原始定义输出, 不取负号; LCVOLES1 为反向因子, 回测层 direction="low"。

前视: 只读 T 日截面 (window=1); 无 shift / bfill / merge。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency

MX_SELL_N = "ugreen_cn_eq_stock_l2tail_1d_smallsell_n"
MX_SELL_BELOW_N = "ugreen_cn_eq_stock_l2tail_1d_smallsell_below_n"
MX_BUY_N = "ugreen_cn_eq_stock_l2tail_1d_smallbuy_n"
MX_BUY_ABOVE_N = "ugreen_cn_eq_stock_l2tail_1d_smallbuy_above_n"
MX_SELL_BELOW_QTY = "ugreen_cn_eq_stock_l2tail_1d_smallsell_below_qty"
MX_SELL_BELOW_QDEV = "ugreen_cn_eq_stock_l2tail_1d_smallsell_below_qdev"


def _ratio(data: dict, num: str, den: str) -> pd.Series:
    """T 日截面 num / den, 分母 ≤ 0 或缺失时缺失 (📖 脚本: 分母为 0 的股票不输出)。"""
    n = data[num].iloc[-1].astype("float64")
    d = data[den].iloc[-1].astype("float64")
    out = (n / d).where(d > 0)
    return out.replace([np.inf, -np.inf], np.nan)


class Factor(BaseFactor):
    """小单改进卖出反弹占比尾盘 — 尾盘小单主动卖成交中 成交价 < 收盘价 的笔数占比 (反向)。"""

    factor_code = "L2_TAIL_LCVOLES1"
    factor_name = "小单改进卖出反弹占比尾盘"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘 (成交时刻≥14:30) 小单 (单笔成交额<2万) 主动卖出成交中 成交价<收盘价 的笔数占比 (0~1); 通联 LCVOLES1 复现, 主动卖口径按 HCVOLES2 对称推断; 方向: 反向 (越低越好)"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_BELOW_N, window=1), Dependency(MX_SELL_N, window=1))

    def calc(self, data: dict) -> pd.Series:
        return _ratio(data, MX_SELL_BELOW_N, MX_SELL_N)


class HCVOLES2Factor(BaseFactor):
    """小单改进买入浮亏占比尾盘 — 尾盘小单主动买成交中 成交价 > 收盘价 的笔数占比 (正向)。"""

    factor_code = "L2_TAIL_HCVOLES2"
    factor_name = "小单改进买入浮亏占比尾盘"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘 (成交时刻≥14:30) 小单 (单笔成交额<2万) 主动买入成交中 成交价>收盘价 的笔数占比 (0~1); 通联 HCVOLES2 复现, 口径 = 内部便携包 (与 21 机中间层逐股一致); 方向: 正向"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_ABOVE_N, window=1), Dependency(MX_BUY_N, window=1))

    def calc(self, data: dict) -> pd.Series:
        return _ratio(data, MX_BUY_ABOVE_N, MX_BUY_N)


class LCPESFactor(BaseFactor):
    """小单改进卖出反弹偏离尾盘 — 尾盘小单主动卖中 成交价 < 收盘价 部分的股数加权平均偏离 (bps, ≤0; 正向)。"""

    factor_code = "L2_TAIL_LCPES"
    factor_name = "小单改进卖出反弹偏离尾盘"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘 (成交时刻≥14:30) 小单 (单笔成交额<2万) 主动卖出中 成交价<收盘价 部分的股数加权平均偏离 (bps, 恒≤0); 通联 LCPES 复现, 主动卖口径为对称推断; 方向: 正向 (越接近 0 越好)"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_BELOW_QDEV, window=1), Dependency(MX_SELL_BELOW_QTY, window=1))

    def calc(self, data: dict) -> pd.Series:
        return _ratio(data, MX_SELL_BELOW_QDEV, MX_SELL_BELOW_QTY)


# ═══════════════ 通联 H2L / DER 全库 (SPEC §13; 由 exploration/gen_factor_py.py 依 _factor_specs.csv 生成, 勿手改) ═══════════════

ROLL_MIN_FRAC = 0.5   # 有效天 ≥ 窗口一半才出值 (20 日窗口 = 10 天, 同 FAA 脚本 min_periods=10)

MX_ACTIVE_SELL_OPEN = "ugreen_cn_eq_stock_h2lder_1d_active_sell_open"
MX_AMP_VOLATILITY = "ugreen_cn_eq_stock_h2lder_1d_amp_volatility"
MX_APB_1D = "ugreen_cn_eq_stock_h2lder_1d_apb_1d"
MX_ARPP_1D = "ugreen_cn_eq_stock_h2lder_1d_arpp_1d"
MX_BCVP = "ugreen_cn_eq_stock_h2lder_1d_bcvp"
MX_BCVP15MIN = "ugreen_cn_eq_stock_h2lder_1d_bcvp15min"
MX_CLOSE_VOLUME_RATE = "ugreen_cn_eq_stock_h2lder_1d_close_volume_rate"
MX_D_AMIHUD = "ugreen_cn_eq_stock_h2lder_1d_d_amihud"
MX_D_AOVP5 = "ugreen_cn_eq_stock_h2lder_1d_d_aovp5"
MX_D_APT_Q50_MEAN = "ugreen_cn_eq_stock_h2lder_1d_d_apt_q50_mean"
MX_D_CORR_VPL = "ugreen_cn_eq_stock_h2lder_1d_d_corr_vpl"
MX_D_ISKEW_CO = "ugreen_cn_eq_stock_h2lder_1d_d_iskew_co"
MX_D_MTE = "ugreen_cn_eq_stock_h2lder_1d_d_mte"
MX_D_MTS = "ugreen_cn_eq_stock_h2lder_1d_d_mts"
MX_D_N_SD = "ugreen_cn_eq_stock_h2lder_1d_d_n_sd"
MX_D_R_MEAN = "ugreen_cn_eq_stock_h2lder_1d_d_r_mean"
MX_D_RVOLC = "ugreen_cn_eq_stock_h2lder_1d_d_rvolc"
MX_D_UPP = "ugreen_cn_eq_stock_h2lder_1d_d_upp"
MX_D_VOLL = "ugreen_cn_eq_stock_h2lder_1d_d_voll"
MX_D_VR30 = "ugreen_cn_eq_stock_h2lder_1d_d_vr30"
MX_DP_NEG_DP_NEG_CORR = "ugreen_cn_eq_stock_h2lder_1d_dp_neg_dp_neg_corr"
MX_DP_NEG_P_CORR = "ugreen_cn_eq_stock_h2lder_1d_dp_neg_p_corr"
MX_DP_POS_DP_POS_CORR = "ugreen_cn_eq_stock_h2lder_1d_dp_pos_dp_pos_corr"
MX_DP_POS_P_CORR = "ugreen_cn_eq_stock_h2lder_1d_dp_pos_p_corr"
MX_DV_NEG_DP_NEG_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_neg_dp_neg_corr"
MX_DV_NEG_DP_POS_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_neg_dp_pos_corr"
MX_DV_NEG_DV_NEG_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_neg_dv_neg_corr"
MX_DV_NEG_DV_POS_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_neg_dv_pos_corr"
MX_DV_NEG_V_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_neg_v_corr"
MX_DV_POS_DP_NEG_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_pos_dp_neg_corr"
MX_DV_POS_DP_POS_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_pos_dp_pos_corr"
MX_DV_POS_DV_NEG_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_pos_dv_neg_corr"
MX_DV_POS_DV_POS_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_pos_dv_pos_corr"
MX_DV_POS_V_CORR = "ugreen_cn_eq_stock_h2lder_1d_dv_pos_v_corr"
MX_ECV = "ugreen_cn_eq_stock_h2lder_1d_ecv"
MX_IKURT_MIN = "ugreen_cn_eq_stock_h2lder_1d_ikurt_min"
MX_IMPROVED_REVERSE = "ugreen_cn_eq_stock_h2lder_1d_improved_reverse"
MX_INTRADAY_BETA = "ugreen_cn_eq_stock_h2lder_1d_intraday_beta"
MX_INTRADAY_CORR = "ugreen_cn_eq_stock_h2lder_1d_intraday_corr"
MX_INTRADAY_MOMENTUM = "ugreen_cn_eq_stock_h2lder_1d_intraday_momentum"
MX_INTRADAY_MOMENTUM_0H = "ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_0h"
MX_INTRADAY_MOMENTUM_1H = "ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_1h"
MX_INTRADAY_MOMENTUM_2H = "ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_2h"
MX_INTRADAY_MOMENTUM_3H = "ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_3h"
MX_INTRADAY_MOMENTUM_4H = "ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_4h"
MX_ISKEW_MIN = "ugreen_cn_eq_stock_h2lder_1d_iskew_min"
MX_IVOL_MIN = "ugreen_cn_eq_stock_h2lder_1d_ivol_min"
MX_MOM_L = "ugreen_cn_eq_stock_h2lder_1d_mom_l"
MX_NCV = "ugreen_cn_eq_stock_h2lder_1d_ncv"
MX_NCV_GE = "ugreen_cn_eq_stock_h2lder_1d_ncv_ge"
MX_NET_INFLOW_L_RATIO = "ugreen_cn_eq_stock_h2lder_1d_net_inflow_l_ratio"
MX_OBCVP_ORI = "ugreen_cn_eq_stock_h2lder_1d_obcvp_ori"
MX_OCVP = "ugreen_cn_eq_stock_h2lder_1d_ocvp"
MX_OPEN_VOLUME_RATE = "ugreen_cn_eq_stock_h2lder_1d_open_volume_rate"
MX_OV_INTRADAY_REVERSE = "ugreen_cn_eq_stock_h2lder_1d_ov_intraday_reverse"
MX_OVP = "ugreen_cn_eq_stock_h2lder_1d_ovp"
MX_PCV = "ugreen_cn_eq_stock_h2lder_1d_pcv"
MX_PCV_GE = "ugreen_cn_eq_stock_h2lder_1d_pcv_ge"
MX_PROFIT_WAVE = "ugreen_cn_eq_stock_h2lder_1d_profit_wave"
MX_RET_AM = "ugreen_cn_eq_stock_h2lder_1d_ret_am"
MX_RET_INTRADAY = "ugreen_cn_eq_stock_h2lder_1d_ret_intraday"
MX_RET_PM = "ugreen_cn_eq_stock_h2lder_1d_ret_pm"
MX_REVERSE_VOLUME = "ugreen_cn_eq_stock_h2lder_1d_reverse_volume"
MX_REVERSE_VOLUME_CUT = "ugreen_cn_eq_stock_h2lder_1d_reverse_volume_cut"
MX_RKURT = "ugreen_cn_eq_stock_h2lder_1d_rkurt"
MX_RSJ_RATIO = "ugreen_cn_eq_stock_h2lder_1d_rsj_ratio"
MX_RSKEW = "ugreen_cn_eq_stock_h2lder_1d_rskew"
MX_RV_CORR = "ugreen_cn_eq_stock_h2lder_1d_rv_corr"
MX_RVOL = "ugreen_cn_eq_stock_h2lder_1d_rvol"
MX_TCV = "ugreen_cn_eq_stock_h2lder_1d_tcv"
MX_TCV_L = "ugreen_cn_eq_stock_h2lder_1d_tcv_l"
MX_TR_0H = "ugreen_cn_eq_stock_h2lder_1d_tr_0h"
MX_TR_1H = "ugreen_cn_eq_stock_h2lder_1d_tr_1h"
MX_TR_2H = "ugreen_cn_eq_stock_h2lder_1d_tr_2h"
MX_TR_3H = "ugreen_cn_eq_stock_h2lder_1d_tr_3h"
MX_TR_4H = "ugreen_cn_eq_stock_h2lder_1d_tr_4h"
MX_TR_INTRADAY = "ugreen_cn_eq_stock_h2lder_1d_tr_intraday"
MX_TR_YESTERDAY = "ugreen_cn_eq_stock_h2lder_1d_tr_yesterday"
MX_TRAJ_LIQ = "ugreen_cn_eq_stock_h2lder_1d_traj_liq"
MX_TRAJ_LIQ_1 = "ugreen_cn_eq_stock_h2lder_1d_traj_liq_1"
MX_TRKURT = "ugreen_cn_eq_stock_h2lder_1d_trkurt"
MX_TRSKEW = "ugreen_cn_eq_stock_h2lder_1d_trskew"
MX_TRVOL = "ugreen_cn_eq_stock_h2lder_1d_trvol"
MX_UP_VOL_RATIO = "ugreen_cn_eq_stock_h2lder_1d_up_vol_ratio"
MX_VKURT = "ugreen_cn_eq_stock_h2lder_1d_vkurt"
MX_VOLUME_PEAK_COUNT = "ugreen_cn_eq_stock_h2lder_1d_volume_peak_count"
MX_VOLUME_RATIO = "ugreen_cn_eq_stock_h2lder_1d_volume_ratio"
MX_VVOL = "ugreen_cn_eq_stock_h2lder_1d_vvol"
MX_VWAP_1D = "ugreen_cn_eq_stock_h2lder_1d_vwap_1d"
MX_VWCE = "ugreen_cn_eq_stock_h2lder_1d_vwce"
MX_VWCR = "ugreen_cn_eq_stock_h2lder_1d_vwcr"
MX_VWCS = "ugreen_cn_eq_stock_h2lder_1d_vwcs"
MX_VWPIN = "ugreen_cn_eq_stock_h2lder_1d_vwpin"
MX_VWTE = "ugreen_cn_eq_stock_h2lder_1d_vwte"
MX_ACT = "ugreen_cn_eq_stock_tlder_1d_act"
MX_ACTIVE_BUY_RATIO_INTRA = "ugreen_cn_eq_stock_tlder_1d_active_buy_ratio_intra"
MX_ACTIVE_NET_BUY_INT_INTRA = "ugreen_cn_eq_stock_tlder_1d_active_net_buy_int_intra"
MX_ACTIVE_NET_BUY_INT_OPEN = "ugreen_cn_eq_stock_tlder_1d_active_net_buy_int_open"
MX_APT_EIGHTY = "ugreen_cn_eq_stock_tlder_1d_apt_eighty"
MX_BB_SB_BS_LS = "ugreen_cn_eq_stock_tlder_1d_bb_sb_bs_ls"
MX_BB_SB_BS_SS = "ugreen_cn_eq_stock_tlder_1d_bb_sb_bs_ss"
MX_BB_SB_SS_LS = "ugreen_cn_eq_stock_tlder_1d_bb_sb_ss_ls"
MX_BEHAVIOR_SENTIMENT = "ugreen_cn_eq_stock_tlder_1d_behavior_sentiment"
MX_BIG_B_BIG_S_1P0_AFO = "ugreen_cn_eq_stock_tlder_1d_big_b_big_s_1p0_afo"
MX_BIG_B_BIG_S_1P0_BFC = "ugreen_cn_eq_stock_tlder_1d_big_b_big_s_1p0_bfc"
MX_BIGBUY_1P0_AFO = "ugreen_cn_eq_stock_tlder_1d_bigbuy_1p0_afo"
MX_BIGBUY_BIGSELL_1P0 = "ugreen_cn_eq_stock_tlder_1d_bigbuy_bigsell_1p0"
MX_BUY_ACTIVE_RATE = "ugreen_cn_eq_stock_tlder_1d_buy_active_rate"
MX_BUY_CONCENTRATE = "ugreen_cn_eq_stock_tlder_1d_buy_concentrate"
MX_BUY_NUMBER = "ugreen_cn_eq_stock_tlder_1d_buy_number"
MX_BUY_RATIO_L = "ugreen_cn_eq_stock_tlder_1d_buy_ratio_l"
MX_BUY_RATIO_L_TRANS_O = "ugreen_cn_eq_stock_tlder_1d_buy_ratio_l_trans_o"
MX_BUY_T_OR_CP = "ugreen_cn_eq_stock_tlder_1d_buy_t_or_cp"
MX_BUY_T_OR_OP1 = "ugreen_cn_eq_stock_tlder_1d_buy_t_or_op1"
MX_BUY_T_OR_OP2 = "ugreen_cn_eq_stock_tlder_1d_buy_t_or_op2"
MX_BUY_W_OR_OP1 = "ugreen_cn_eq_stock_tlder_1d_buy_w_or_op1"
MX_BUYSELL_SHEET = "ugreen_cn_eq_stock_tlder_1d_buysell_sheet"
MX_CPQSI = "ugreen_cn_eq_stock_tlder_1d_cpqsi"
MX_DEAL_AMOUNT_VOL = "ugreen_cn_eq_stock_tlder_1d_deal_amount_vol"
MX_DOWN_LIMIT = "ugreen_cn_eq_stock_tlder_1d_down_limit"
MX_EARLY_BUY_SELL_RATIO = "ugreen_cn_eq_stock_tlder_1d_early_buy_sell_ratio"
MX_INTENT_INT_OPEN = "ugreen_cn_eq_stock_tlder_1d_intent_int_open"
MX_INTENT_RATIO_OPEN = "ugreen_cn_eq_stock_tlder_1d_intent_ratio_open"
MX_JUMP_RET = "ugreen_cn_eq_stock_tlder_1d_jump_ret"
MX_L_ACT = "ugreen_cn_eq_stock_tlder_1d_l_act"
MX_L_ORDER_RATIO = "ugreen_cn_eq_stock_tlder_1d_l_order_ratio"
MX_LAST_HALF_MINUTE_RET = "ugreen_cn_eq_stock_tlder_1d_last_half_minute_ret"
MX_LAST_MINUTE_RET = "ugreen_cn_eq_stock_tlder_1d_last_minute_ret"
MX_LAST_QUARTER_MINUTE_RET = "ugreen_cn_eq_stock_tlder_1d_last_quarter_minute_ret"
MX_LIMIT_BUY_LIMIT_OR = "ugreen_cn_eq_stock_tlder_1d_limit_buy_limit_or"
MX_LMS = "ugreen_cn_eq_stock_tlder_1d_lms"
MX_M_ACT = "ugreen_cn_eq_stock_tlder_1d_m_act"
MX_M_ORDER_RATIO = "ugreen_cn_eq_stock_tlder_1d_m_order_ratio"
MX_MARKET_B_LIMIT_B_OR = "ugreen_cn_eq_stock_tlder_1d_market_b_limit_b_or"
MX_MARKET_B_LIMIT_S_OR = "ugreen_cn_eq_stock_tlder_1d_market_b_limit_s_or"
MX_MARKET_BUY_MARKET_OR = "ugreen_cn_eq_stock_tlder_1d_market_buy_market_or"
MX_MARKET_LIMIT_OR = "ugreen_cn_eq_stock_tlder_1d_market_limit_or"
MX_MARKET_OR = "ugreen_cn_eq_stock_tlder_1d_market_or"
MX_MARKET_S_LIMIT_B_OR = "ugreen_cn_eq_stock_tlder_1d_market_s_limit_b_or"
MX_MARKET_S_LIMIT_S_OR = "ugreen_cn_eq_stock_tlder_1d_market_s_limit_s_or"
MX_NET_ACTIVE_INT_OPEN = "ugreen_cn_eq_stock_tlder_1d_net_active_int_open"
MX_NET_BUY_RATIO_L = "ugreen_cn_eq_stock_tlder_1d_net_buy_ratio_l"
MX_NET_INFLOW_L_RATIO_L = "ugreen_cn_eq_stock_tlder_1d_net_inflow_l_ratio_l"
MX_OIR = "ugreen_cn_eq_stock_tlder_1d_oir"
MX_ORDER_CONCENTRATE = "ugreen_cn_eq_stock_tlder_1d_order_concentrate"
MX_ORDER_ISLAND_BUY_MU = "ugreen_cn_eq_stock_tlder_1d_order_island_buy_mu"
MX_ORDER_ISLAND_BUY_SD = "ugreen_cn_eq_stock_tlder_1d_order_island_buy_sd"
MX_ORDER_ISLAND_SELL_MU = "ugreen_cn_eq_stock_tlder_1d_order_island_sell_mu"
MX_ORDER_ISLAND_SELL_SD = "ugreen_cn_eq_stock_tlder_1d_order_island_sell_sd"
MX_ORDER_RATIO_L = "ugreen_cn_eq_stock_tlder_1d_order_ratio_l"
MX_OVERNIGHT_RET = "ugreen_cn_eq_stock_tlder_1d_overnight_ret"
MX_PRESSURE = "ugreen_cn_eq_stock_tlder_1d_pressure"
MX_PRSI = "ugreen_cn_eq_stock_tlder_1d_prsi"
MX_RL_OBC_ORDER_RATIO = "ugreen_cn_eq_stock_tlder_1d_rl_obc_order_ratio"
MX_S_ACT = "ugreen_cn_eq_stock_tlder_1d_s_act"
MX_S_ORDER_RATIO = "ugreen_cn_eq_stock_tlder_1d_s_order_ratio"
MX_SB_SB_BS_LS_BFC = "ugreen_cn_eq_stock_tlder_1d_sb_sb_bs_ls_bfc"
MX_SB_SB_SS_LS = "ugreen_cn_eq_stock_tlder_1d_sb_sb_ss_ls"
MX_SELL_CONCENTRATE = "ugreen_cn_eq_stock_tlder_1d_sell_concentrate"
MX_SELL_NUMBER = "ugreen_cn_eq_stock_tlder_1d_sell_number"
MX_SELL_PLUS_BUY = "ugreen_cn_eq_stock_tlder_1d_sell_plus_buy"
MX_SELL_RATIO_L = "ugreen_cn_eq_stock_tlder_1d_sell_ratio_l"
MX_SELL_SUB_BUY = "ugreen_cn_eq_stock_tlder_1d_sell_sub_buy"
MX_SELL_T_OR_CP = "ugreen_cn_eq_stock_tlder_1d_sell_t_or_cp"
MX_SELL_T_OR_OP1 = "ugreen_cn_eq_stock_tlder_1d_sell_t_or_op1"
MX_SELL_T_OR_OP2 = "ugreen_cn_eq_stock_tlder_1d_sell_t_or_op2"
MX_SELL_W_OR_OP1 = "ugreen_cn_eq_stock_tlder_1d_sell_w_or_op1"
MX_SHORT_B_LONG_S_1P0 = "ugreen_cn_eq_stock_tlder_1d_short_b_long_s_1p0"
MX_STAGE_ONE_COMMISSION = "ugreen_cn_eq_stock_tlder_1d_stage_one_commission"
MX_STAGE_ONE_DOWN_LIMIT = "ugreen_cn_eq_stock_tlder_1d_stage_one_down_limit"
MX_STAGE_ONE_RET = "ugreen_cn_eq_stock_tlder_1d_stage_one_ret"
MX_STAGE_ONE_UP_LIMIT = "ugreen_cn_eq_stock_tlder_1d_stage_one_up_limit"
MX_STAGE_TWO_CLOSE = "ugreen_cn_eq_stock_tlder_1d_stage_two_close"
MX_STAGE_TWO_COMMISSION = "ugreen_cn_eq_stock_tlder_1d_stage_two_commission"
MX_STAGE_TWO_LAST_UP = "ugreen_cn_eq_stock_tlder_1d_stage_two_last_up"
MX_STAGE_TWO_LEAVE_RATIO = "ugreen_cn_eq_stock_tlder_1d_stage_two_leave_ratio"
MX_STAGE_TWO_RET = "ugreen_cn_eq_stock_tlder_1d_stage_two_ret"
MX_T_OR_CP = "ugreen_cn_eq_stock_tlder_1d_t_or_cp"
MX_T_OR_OP1 = "ugreen_cn_eq_stock_tlder_1d_t_or_op1"
MX_T_OR_OP2 = "ugreen_cn_eq_stock_tlder_1d_t_or_op2"
MX_TOX = "ugreen_cn_eq_stock_tlder_1d_tox"
MX_TRADE_CBUY_RATIO = "ugreen_cn_eq_stock_tlder_1d_trade_cbuy_ratio"
MX_TRADE_CRATIO = "ugreen_cn_eq_stock_tlder_1d_trade_cratio"
MX_TRADE_CSELL_RATIO = "ugreen_cn_eq_stock_tlder_1d_trade_csell_ratio"
MX_TRADE_IMB_FOLLOW = "ugreen_cn_eq_stock_tlder_1d_trade_imb_follow"
MX_TRADE_IMB_ISOLATE = "ugreen_cn_eq_stock_tlder_1d_trade_imb_isolate"
MX_UP_LIMIT = "ugreen_cn_eq_stock_tlder_1d_up_limit"
MX_VOI = "ugreen_cn_eq_stock_tlder_1d_voi"
MX_VOLUME_RATIO_AUCTION = "ugreen_cn_eq_stock_tlder_1d_volume_ratio_auction"
MX_W_OR_OP1 = "ugreen_cn_eq_stock_tlder_1d_w_or_op1"
MX_WEIGHTED_PRICE = "ugreen_cn_eq_stock_tlder_1d_weighted_price"
MX_X_ACT = "ugreen_cn_eq_stock_tlder_1d_x_act"
MX_XLS_ORDER_RATIO = "ugreen_cn_eq_stock_tlder_1d_xls_order_ratio"


def _w(data: dict, field: str) -> pd.DataFrame:
    return data[field].astype("float64").replace([np.inf, -np.inf], np.nan)


def _roll(data: dict, field: str, how: str, min_periods: int = 10) -> pd.Series:
    """窗口内按股票求均值 (mean) / 样本标准差 (std, ddof=1) / 变异系数 (cv = std ÷ |mean|); raw = 当日值。有效天不足 min_periods 置空。"""
    w = _w(data, field)
    if how == "raw":
        return w.iloc[-1]
    if how == "cv":
        out = w.std(axis=0, ddof=1) / w.mean(axis=0).abs()
    else:
        out = w.mean(axis=0) if how == "mean" else w.std(axis=0, ddof=1)
    return out.where(w.notna().sum(axis=0) >= min_periods)


def _cslogres(data: dict, field: str, refs: tuple, min_periods: int = 10) -> pd.Series:
    """先滚动、再截面对数回归取残差 (SPEC §13.12): 主列与参与列之和 (缺值按 0 计) 各自窗口均值,
    再在当日全部有值的股票上 OLS log(主) = a + b·log(和), 返回残差。股票数 < 100 时全空。"""
    y = _w(data, field)
    tot = sum(_w(data, f).fillna(0) for f in refs)
    ym = y.mean(axis=0).where(y.notna().sum(axis=0) >= min_periods)
    xm = tot.mean(axis=0)
    a, b = np.log(ym.where(ym > 0)), np.log(xm.where(xm > 0))
    m = a.notna() & b.notna()
    if m.sum() < 100:
        return pd.Series(np.nan, index=ym.index)
    k, c = np.polyfit(b[m], a[m], 1)
    return (a - (k * b + c)).where(m)


TR_PURE_REFORM_W = (-0.243, -0.213, 1.0, 0.957, -1.209)   # [拟合值] 五段纯净换手权重 (SPEC §13.12)


def _cslogres_reform(data: dict, field: str, refs: tuple, min_periods: int = 10) -> pd.Series:
    """结构化纯净换手: refs (TR_0H..TR_4H) 各自 _cslogres 后按 TR_PURE_REFORM_W 加权求和。"""
    return sum(wt * _cslogres(data, f, refs, min_periods) for wt, f in zip(TR_PURE_REFORM_W, refs))


def _diffmean(data: dict, field: str, refs: tuple, min_periods: int = 20) -> pd.Series:
    """(主 − 参与列) 的窗口均值, 有效天须 ≥ min_periods。"""
    d = _w(data, field) - _w(data, refs[0])
    return d.mean(axis=0).where(d.notna().sum(axis=0) >= min_periods)


class DerAct(BaseFactor):
    """通联 DER ACT — 通联 DER 复现 (ok): ACT 的当日值; 对通联真值 |截面秩相关| 0.967; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_ACT"
    factor_name = "通联 DER ACT"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ACT 的当日值; 对通联真值 |截面秩相关| 0.967; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ACT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ACT, "raw", 1)


class DerActiveBuyRatioIntra(BaseFactor):
    """通联 DER ACTIVE_BUY_RATIO_INTRA — 通联 DER 复现 (ok): ACTIVE_BUY_RATIO_INTRA 的当日值; 对通联真值 |截面秩相关| 0.998; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ACTIVE_BUY_RATIO_INTRA"
    factor_name = "通联 DER ACTIVE_BUY_RATIO_INTRA"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ACTIVE_BUY_RATIO_INTRA 的当日值; 对通联真值 |截面秩相关| 0.998; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ACTIVE_BUY_RATIO_INTRA, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ACTIVE_BUY_RATIO_INTRA, "raw", 1)


class DerActiveNetBuyIntIntra(BaseFactor):
    """通联 DER ACTIVE_NET_BUY_INT_INTRA — 通联 DER 复现 (ok): ACTIVE_NET_BUY_INT_INTRA 的当日值; 对通联真值 |截面秩相关| 0.957; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ACTIVE_NET_BUY_INT_INTRA"
    factor_name = "通联 DER ACTIVE_NET_BUY_INT_INTRA"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ACTIVE_NET_BUY_INT_INTRA 的当日值; 对通联真值 |截面秩相关| 0.957; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ACTIVE_NET_BUY_INT_INTRA, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ACTIVE_NET_BUY_INT_INTRA, "raw", 1)


class DerActiveNetBuyIntOpen(BaseFactor):
    """通联 DER ACTIVE_NET_BUY_INT_OPEN — 通联 DER 复现 (ok): ACTIVE_NET_BUY_INT_OPEN 的当日值; 对通联真值 |截面秩相关| 0.955; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ACTIVE_NET_BUY_INT_OPEN"
    factor_name = "通联 DER ACTIVE_NET_BUY_INT_OPEN"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ACTIVE_NET_BUY_INT_OPEN 的当日值; 对通联真值 |截面秩相关| 0.955; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ACTIVE_NET_BUY_INT_OPEN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ACTIVE_NET_BUY_INT_OPEN, "raw", 1)


class DerActiveSellOpen(BaseFactor):
    """通联 DER ACTIVE_SELL_OPEN — 通联 DER 复现 (partial): ACTIVE_SELL_OPEN 的当日值; 对通联真值 |截面秩相关| 0.802; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_ACTIVE_SELL_OPEN"
    factor_name = "通联 DER ACTIVE_SELL_OPEN"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): ACTIVE_SELL_OPEN 的当日值; 对通联真值 |截面秩相关| 0.802; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ACTIVE_SELL_OPEN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ACTIVE_SELL_OPEN, "raw", 1)


class DerAmpVolatility(BaseFactor):
    """通联 DER AMP_VOLATILITY — 通联 DER 复现 (ok): AMP_VOLATILITY 的当日值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_AMP_VOLATILITY"
    factor_name = "通联 DER AMP_VOLATILITY"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): AMP_VOLATILITY 的当日值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_AMP_VOLATILITY, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_AMP_VOLATILITY, "raw", 1)


class DerApb1d(BaseFactor):
    """通联 DER APB_1D — 通联 DER 复现 (ok): APB_1D 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_APB_1D"
    factor_name = "通联 DER APB_1D"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): APB_1D 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_APB_1D, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_APB_1D, "raw", 1)


class DerAptEighty(BaseFactor):
    """通联 DER APT_EIGHTY — 通联 DER 复现 (ok): APT_EIGHTY 的当日值; 对通联真值 |截面秩相关| 0.961; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_APT_EIGHTY"
    factor_name = "通联 DER APT_EIGHTY"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): APT_EIGHTY 的当日值; 对通联真值 |截面秩相关| 0.961; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_APT_EIGHTY, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_APT_EIGHTY, "raw", 1)


class DerArpp1d(BaseFactor):
    """通联 DER ARPP_1D — 通联 DER 复现 (ok): ARPP_1D 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ARPP_1D"
    factor_name = "通联 DER ARPP_1D"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ARPP_1D 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ARPP_1D, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ARPP_1D, "raw", 1)


class DerBbSbBsLs(BaseFactor):
    """通联 DER BB_SB_BS_LS — 通联 DER 复现 (ok): BB_SB_BS_LS 的当日值; 对通联真值 |截面秩相关| 0.987; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BB_SB_BS_LS"
    factor_name = "通联 DER BB_SB_BS_LS"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BB_SB_BS_LS 的当日值; 对通联真值 |截面秩相关| 0.987; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BB_SB_BS_LS, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BB_SB_BS_LS, "raw", 1)


class DerBbSbBsSs(BaseFactor):
    """通联 DER BB_SB_BS_SS — 通联 DER 复现 (ok): BB_SB_BS_SS 的当日值; 对通联真值 |截面秩相关| 0.987; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BB_SB_BS_SS"
    factor_name = "通联 DER BB_SB_BS_SS"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BB_SB_BS_SS 的当日值; 对通联真值 |截面秩相关| 0.987; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BB_SB_BS_SS, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BB_SB_BS_SS, "raw", 1)


class DerBbSbSsLs(BaseFactor):
    """通联 DER BB_SB_SS_LS — 通联 DER 复现 (ok): BB_SB_SS_LS 的当日值; 对通联真值 |截面秩相关| 0.977; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BB_SB_SS_LS"
    factor_name = "通联 DER BB_SB_SS_LS"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BB_SB_SS_LS 的当日值; 对通联真值 |截面秩相关| 0.977; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BB_SB_SS_LS, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BB_SB_SS_LS, "raw", 1)


class DerBcvp(BaseFactor):
    """通联 DER BCVP — 通联 DER 复现 (ok): BCVP 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BCVP"
    factor_name = "通联 DER BCVP"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BCVP 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BCVP, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BCVP, "raw", 1)


class DerBcvp15min(BaseFactor):
    """通联 DER BCVP15MIN — 通联 DER 复现 (ok): BCVP15MIN 的当日值; 对通联真值 |截面秩相关| 0.967; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BCVP15MIN"
    factor_name = "通联 DER BCVP15MIN"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BCVP15MIN 的当日值; 对通联真值 |截面秩相关| 0.967; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BCVP15MIN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BCVP15MIN, "raw", 1)


class DerBehaviorSentiment(BaseFactor):
    """通联 DER BEHAVIOR_SENTIMENT — 通联 DER 复现 (ok): BEHAVIOR_SENTIMENT 的当日值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_BEHAVIOR_SENTIMENT"
    factor_name = "通联 DER BEHAVIOR_SENTIMENT"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BEHAVIOR_SENTIMENT 的当日值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BEHAVIOR_SENTIMENT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BEHAVIOR_SENTIMENT, "raw", 1)


class DerBigbuy1p0Afo(BaseFactor):
    """通联 DER BIGBUY_1P0_AFO — 通联 DER 复现 (ok): BIGBUY_1P0_AFO 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BIGBUY_1P0_AFO"
    factor_name = "通联 DER BIGBUY_1P0_AFO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BIGBUY_1P0_AFO 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BIGBUY_1P0_AFO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BIGBUY_1P0_AFO, "raw", 1)


class DerBigbuyBigsell1p0(BaseFactor):
    """通联 DER BIGBUY_BIGSELL_1P0 — 通联 DER 复现 (ok): BIGBUY_BIGSELL_1P0 的当日值; 对通联真值 |截面秩相关| 0.998; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BIGBUY_BIGSELL_1P0"
    factor_name = "通联 DER BIGBUY_BIGSELL_1P0"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BIGBUY_BIGSELL_1P0 的当日值; 对通联真值 |截面秩相关| 0.998; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BIGBUY_BIGSELL_1P0, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BIGBUY_BIGSELL_1P0, "raw", 1)


class DerBigBBigS1p0Afo(BaseFactor):
    """通联 DER BIG_B_BIG_S_1P0_AFO — 通联 DER 复现 (ok): BIG_B_BIG_S_1P0_AFO 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BIG_B_BIG_S_1P0_AFO"
    factor_name = "通联 DER BIG_B_BIG_S_1P0_AFO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BIG_B_BIG_S_1P0_AFO 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BIG_B_BIG_S_1P0_AFO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BIG_B_BIG_S_1P0_AFO, "raw", 1)


class DerBigBBigS1p0Bfc(BaseFactor):
    """通联 DER BIG_B_BIG_S_1P0_BFC — 通联 DER 复现 (ok): BIG_B_BIG_S_1P0_BFC 的当日值; 对通联真值 |截面秩相关| 0.991; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BIG_B_BIG_S_1P0_BFC"
    factor_name = "通联 DER BIG_B_BIG_S_1P0_BFC"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BIG_B_BIG_S_1P0_BFC 的当日值; 对通联真值 |截面秩相关| 0.991; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BIG_B_BIG_S_1P0_BFC, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BIG_B_BIG_S_1P0_BFC, "raw", 1)


class DerBuysellSheet(BaseFactor):
    """通联 DER BUYSELL_SHEET — 通联 DER 复现 (partial): BUYSELL_SHEET 的当日值; 对通联真值 |截面秩相关| 0.900; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BUYSELL_SHEET"
    factor_name = "通联 DER BUYSELL_SHEET"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): BUYSELL_SHEET 的当日值; 对通联真值 |截面秩相关| 0.900; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUYSELL_SHEET, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUYSELL_SHEET, "raw", 1)


class DerBuyConcentrate(BaseFactor):
    """通联 DER BUY_CONCENTRATE — 通联 DER 复现 (ok): BUY_CONCENTRATE 的当日值; 对通联真值 |截面秩相关| 0.968; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BUY_CONCENTRATE"
    factor_name = "通联 DER BUY_CONCENTRATE"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BUY_CONCENTRATE 的当日值; 对通联真值 |截面秩相关| 0.968; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_CONCENTRATE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUY_CONCENTRATE, "raw", 1)


class DerBuyNumber(BaseFactor):
    """通联 DER BUY_NUMBER — 通联 DER 复现 (ok): BUY_NUMBER 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_BUY_NUMBER"
    factor_name = "通联 DER BUY_NUMBER"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BUY_NUMBER 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_NUMBER, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUY_NUMBER, "raw", 1)


class DerBuyRatioL(BaseFactor):
    """通联 DER BUY_RATIO_L — 通联 DER 复现 (partial): BUY_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.864; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BUY_RATIO_L"
    factor_name = "通联 DER BUY_RATIO_L"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): BUY_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.864; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_RATIO_L, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUY_RATIO_L, "raw", 1)


class DerBuyRatioLTransO(BaseFactor):
    """通联 DER BUY_RATIO_L_TRANS_O — 通联 DER 复现 (ok): BUY_RATIO_L_TRANS_O 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_BUY_RATIO_L_TRANS_O"
    factor_name = "通联 DER BUY_RATIO_L_TRANS_O"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BUY_RATIO_L_TRANS_O 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_RATIO_L_TRANS_O, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUY_RATIO_L_TRANS_O, "raw", 1)


class DerBuyTOrCp(BaseFactor):
    """通联 DER BUY_T_OR_CP — 通联 DER 复现 (ok): BUY_T_OR_CP 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_BUY_T_OR_CP"
    factor_name = "通联 DER BUY_T_OR_CP"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BUY_T_OR_CP 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_T_OR_CP, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUY_T_OR_CP, "raw", 1)


class DerBuyTOrOp1(BaseFactor):
    """通联 DER BUY_T_OR_OP1 — 通联 DER 复现 (ok): BUY_T_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_BUY_T_OR_OP1"
    factor_name = "通联 DER BUY_T_OR_OP1"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BUY_T_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_T_OR_OP1, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUY_T_OR_OP1, "raw", 1)


class DerBuyTOrOp2(BaseFactor):
    """通联 DER BUY_T_OR_OP2 — 通联 DER 复现 (ok): BUY_T_OR_OP2 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_BUY_T_OR_OP2"
    factor_name = "通联 DER BUY_T_OR_OP2"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BUY_T_OR_OP2 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_T_OR_OP2, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUY_T_OR_OP2, "raw", 1)


class DerBuyWOrOp1(BaseFactor):
    """通联 DER BUY_W_OR_OP1 — 通联 DER 复现 (ok): BUY_W_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_BUY_W_OR_OP1"
    factor_name = "通联 DER BUY_W_OR_OP1"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BUY_W_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_W_OR_OP1, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUY_W_OR_OP1, "raw", 1)


class DerCloseVolumeRate(BaseFactor):
    """通联 DER CLOSE_VOLUME_RATE — 通联 DER 复现 (ok): CLOSE_VOLUME_RATE 的当日值; 对通联真值 |截面秩相关| 0.996; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_CLOSE_VOLUME_RATE"
    factor_name = "通联 DER CLOSE_VOLUME_RATE"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): CLOSE_VOLUME_RATE 的当日值; 对通联真值 |截面秩相关| 0.996; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_CLOSE_VOLUME_RATE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_CLOSE_VOLUME_RATE, "raw", 1)


class DerCpqsi(BaseFactor):
    """通联 DER CPQSI — 通联 DER 复现 (partial): CPQSI 的当日值; 对通联真值 |截面秩相关| 0.945; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_CPQSI"
    factor_name = "通联 DER CPQSI"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): CPQSI 的当日值; 对通联真值 |截面秩相关| 0.945; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_CPQSI, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_CPQSI, "raw", 1)


class DerDealAmountVol(BaseFactor):
    """通联 DER DEAL_AMOUNT_VOL — 通联 DER 复现 (partial): DEAL_AMOUNT_VOL 的当日值; 对通联真值 |截面秩相关| 0.863; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DEAL_AMOUNT_VOL"
    factor_name = "通联 DER DEAL_AMOUNT_VOL"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): DEAL_AMOUNT_VOL 的当日值; 对通联真值 |截面秩相关| 0.863; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DEAL_AMOUNT_VOL, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DEAL_AMOUNT_VOL, "raw", 1)


class DerDownLimit(BaseFactor):
    """通联 DER DOWN_LIMIT — 通联 DER 复现 (ok): DOWN_LIMIT 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DOWN_LIMIT"
    factor_name = "通联 DER DOWN_LIMIT"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): DOWN_LIMIT 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DOWN_LIMIT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DOWN_LIMIT, "raw", 1)


class DerDpNegDpNegCorr(BaseFactor):
    """通联 DER DP_NEG_DP_NEG_CORR — 通联 DER 复现 (partial): DP_NEG_DP_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.851; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DP_NEG_DP_NEG_CORR"
    factor_name = "通联 DER DP_NEG_DP_NEG_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): DP_NEG_DP_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.851; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DP_NEG_DP_NEG_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DP_NEG_DP_NEG_CORR, "raw", 1)


class DerDpPosDpPosCorr(BaseFactor):
    """通联 DER DP_POS_DP_POS_CORR — 通联 DER 复现 (partial): DP_POS_DP_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.891; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DP_POS_DP_POS_CORR"
    factor_name = "通联 DER DP_POS_DP_POS_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): DP_POS_DP_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.891; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DP_POS_DP_POS_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DP_POS_DP_POS_CORR, "raw", 1)


class DerDvNegDpNegCorr(BaseFactor):
    """通联 DER DV_NEG_DP_NEG_CORR — 通联 DER 复现 (partial): DV_NEG_DP_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.946; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_NEG_DP_NEG_CORR"
    factor_name = "通联 DER DV_NEG_DP_NEG_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): DV_NEG_DP_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.946; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_DP_NEG_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_DP_NEG_CORR, "raw", 1)


class DerDvNegDpPosCorr(BaseFactor):
    """通联 DER DV_NEG_DP_POS_CORR — 通联 DER 复现 (partial): DV_NEG_DP_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.946; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_NEG_DP_POS_CORR"
    factor_name = "通联 DER DV_NEG_DP_POS_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): DV_NEG_DP_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.946; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_DP_POS_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_DP_POS_CORR, "raw", 1)


class DerDvNegDvNegCorr(BaseFactor):
    """通联 DER DV_NEG_DV_NEG_CORR — 通联 DER 复现 (ok): DV_NEG_DV_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.950; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_NEG_DV_NEG_CORR"
    factor_name = "通联 DER DV_NEG_DV_NEG_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): DV_NEG_DV_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.950; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_DV_NEG_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_DV_NEG_CORR, "raw", 1)


class DerDvNegDvPosCorr(BaseFactor):
    """通联 DER DV_NEG_DV_POS_CORR — 通联 DER 复现 (ok): DV_NEG_DV_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.987; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_NEG_DV_POS_CORR"
    factor_name = "通联 DER DV_NEG_DV_POS_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): DV_NEG_DV_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.987; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_DV_POS_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_DV_POS_CORR, "raw", 1)


class DerDvNegVCorr(BaseFactor):
    """通联 DER DV_NEG_V_CORR — 通联 DER 复现 (ok): DV_NEG_V_CORR 的当日值; 对通联真值 |截面秩相关| 0.983; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_NEG_V_CORR"
    factor_name = "通联 DER DV_NEG_V_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): DV_NEG_V_CORR 的当日值; 对通联真值 |截面秩相关| 0.983; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_V_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_V_CORR, "raw", 1)


class DerDvPosDpNegCorr(BaseFactor):
    """通联 DER DV_POS_DP_NEG_CORR — 通联 DER 复现 (partial): DV_POS_DP_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.851; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_POS_DP_NEG_CORR"
    factor_name = "通联 DER DV_POS_DP_NEG_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): DV_POS_DP_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.851; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_DP_NEG_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_DP_NEG_CORR, "raw", 1)


class DerDvPosDpPosCorr(BaseFactor):
    """通联 DER DV_POS_DP_POS_CORR — 通联 DER 复现 (partial): DV_POS_DP_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.866; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_POS_DP_POS_CORR"
    factor_name = "通联 DER DV_POS_DP_POS_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): DV_POS_DP_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.866; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_DP_POS_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_DP_POS_CORR, "raw", 1)


class DerDvPosDvNegCorr(BaseFactor):
    """通联 DER DV_POS_DV_NEG_CORR — 通联 DER 复现 (partial): DV_POS_DV_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.922; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_POS_DV_NEG_CORR"
    factor_name = "通联 DER DV_POS_DV_NEG_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): DV_POS_DV_NEG_CORR 的当日值; 对通联真值 |截面秩相关| 0.922; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_DV_NEG_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_DV_NEG_CORR, "raw", 1)


class DerDvPosDvPosCorr(BaseFactor):
    """通联 DER DV_POS_DV_POS_CORR — 通联 DER 复现 (ok): DV_POS_DV_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.950; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_POS_DV_POS_CORR"
    factor_name = "通联 DER DV_POS_DV_POS_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): DV_POS_DV_POS_CORR 的当日值; 对通联真值 |截面秩相关| 0.950; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_DV_POS_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_DV_POS_CORR, "raw", 1)


class DerDvPosVCorr(BaseFactor):
    """通联 DER DV_POS_V_CORR — 通联 DER 复现 (partial): DV_POS_V_CORR 的当日值; 对通联真值 |截面秩相关| 0.922; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_DV_POS_V_CORR"
    factor_name = "通联 DER DV_POS_V_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): DV_POS_V_CORR 的当日值; 对通联真值 |截面秩相关| 0.922; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_V_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_V_CORR, "raw", 1)


class DerEarlyBuySellRatio(BaseFactor):
    """通联 DER EARLY_BUY_SELL_RATIO — 通联 DER 复现 (ok): EARLY_BUY_SELL_RATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_EARLY_BUY_SELL_RATIO"
    factor_name = "通联 DER EARLY_BUY_SELL_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): EARLY_BUY_SELL_RATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_EARLY_BUY_SELL_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_EARLY_BUY_SELL_RATIO, "raw", 1)


class DerEcv(BaseFactor):
    """通联 DER ECV — 通联 DER 复现 (ok): ECV 的当日值; 对通联真值 |截面秩相关| 0.981; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ECV"
    factor_name = "通联 DER ECV"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ECV 的当日值; 对通联真值 |截面秩相关| 0.981; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ECV, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ECV, "raw", 1)


class DerIkurtMin(BaseFactor):
    """通联 DER IKURT_MIN — 通联 DER 复现 (partial): IKURT_MIN 的当日值; 对通联真值 |截面秩相关| 0.917; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_IKURT_MIN"
    factor_name = "通联 DER IKURT_MIN"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): IKURT_MIN 的当日值; 对通联真值 |截面秩相关| 0.917; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_IKURT_MIN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_IKURT_MIN, "raw", 1)


class DerImprovedReverse(BaseFactor):
    """通联 DER IMPROVED_REVERSE — 通联 DER 复现 (ok): IMPROVED_REVERSE 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_IMPROVED_REVERSE"
    factor_name = "通联 DER IMPROVED_REVERSE"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): IMPROVED_REVERSE 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_IMPROVED_REVERSE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_IMPROVED_REVERSE, "raw", 1)


class DerIntentIntOpen(BaseFactor):
    """通联 DER INTENT_INT_OPEN — 通联 DER 复现 (partial): INTENT_INT_OPEN 的当日值; 对通联真值 |截面秩相关| 0.902; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_INTENT_INT_OPEN"
    factor_name = "通联 DER INTENT_INT_OPEN"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): INTENT_INT_OPEN 的当日值; 对通联真值 |截面秩相关| 0.902; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTENT_INT_OPEN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTENT_INT_OPEN, "raw", 1)


class DerIntentRatioOpen(BaseFactor):
    """通联 DER INTENT_RATIO_OPEN — 通联 DER 复现 (ok): INTENT_RATIO_OPEN 的当日值; 对通联真值 |截面秩相关| 0.964; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_INTENT_RATIO_OPEN"
    factor_name = "通联 DER INTENT_RATIO_OPEN"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): INTENT_RATIO_OPEN 的当日值; 对通联真值 |截面秩相关| 0.964; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTENT_RATIO_OPEN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTENT_RATIO_OPEN, "raw", 1)


class DerIntradayBeta(BaseFactor):
    """通联 DER INTRADAY_BETA — 通联 DER 复现 (partial): INTRADAY_BETA 的当日值; 对通联真值 |截面秩相关| 0.929; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_INTRADAY_BETA"
    factor_name = "通联 DER INTRADAY_BETA"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): INTRADAY_BETA 的当日值; 对通联真值 |截面秩相关| 0.929; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_BETA, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_BETA, "raw", 1)


class DerIntradayCorr(BaseFactor):
    """通联 DER INTRADAY_CORR — 通联 DER 复现 (ok): INTRADAY_CORR 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_INTRADAY_CORR"
    factor_name = "通联 DER INTRADAY_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): INTRADAY_CORR 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_CORR, "raw", 1)


class DerIntradayMomentum(BaseFactor):
    """通联 DER INTRADAY_MOMENTUM — 通联 DER 复现 (ok): INTRADAY_MOMENTUM 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_INTRADAY_MOMENTUM"
    factor_name = "通联 DER INTRADAY_MOMENTUM"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): INTRADAY_MOMENTUM 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM, "raw", 1)


class DerIntradayMomentum0h(BaseFactor):
    """通联 DER INTRADAY_MOMENTUM_0H — 通联 DER 复现 (partial): INTRADAY_MOMENTUM_0H 的当日值; 对通联真值 |截面秩相关| 0.924; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_INTRADAY_MOMENTUM_0H"
    factor_name = "通联 DER INTRADAY_MOMENTUM_0H"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): INTRADAY_MOMENTUM_0H 的当日值; 对通联真值 |截面秩相关| 0.924; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_0H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_0H, "raw", 1)


class DerIntradayMomentum1h(BaseFactor):
    """通联 DER INTRADAY_MOMENTUM_1H — 通联 DER 复现 (ok): INTRADAY_MOMENTUM_1H 的当日值; 对通联真值 |截面秩相关| 0.979; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_INTRADAY_MOMENTUM_1H"
    factor_name = "通联 DER INTRADAY_MOMENTUM_1H"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): INTRADAY_MOMENTUM_1H 的当日值; 对通联真值 |截面秩相关| 0.979; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_1H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_1H, "raw", 1)


class DerIntradayMomentum2h(BaseFactor):
    """通联 DER INTRADAY_MOMENTUM_2H — 通联 DER 复现 (ok): INTRADAY_MOMENTUM_2H 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_INTRADAY_MOMENTUM_2H"
    factor_name = "通联 DER INTRADAY_MOMENTUM_2H"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): INTRADAY_MOMENTUM_2H 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_2H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_2H, "raw", 1)


class DerIntradayMomentum3h(BaseFactor):
    """通联 DER INTRADAY_MOMENTUM_3H — 通联 DER 复现 (ok): INTRADAY_MOMENTUM_3H 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_INTRADAY_MOMENTUM_3H"
    factor_name = "通联 DER INTRADAY_MOMENTUM_3H"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): INTRADAY_MOMENTUM_3H 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_3H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_3H, "raw", 1)


class DerIntradayMomentum4h(BaseFactor):
    """通联 DER INTRADAY_MOMENTUM_4H — 通联 DER 复现 (ok): INTRADAY_MOMENTUM_4H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_INTRADAY_MOMENTUM_4H"
    factor_name = "通联 DER INTRADAY_MOMENTUM_4H"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): INTRADAY_MOMENTUM_4H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_4H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_4H, "raw", 1)


class DerIskewMin(BaseFactor):
    """通联 DER ISKEW_MIN — 通联 DER 复现 (partial): ISKEW_MIN 的当日值; 对通联真值 |截面秩相关| 0.828; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_ISKEW_MIN"
    factor_name = "通联 DER ISKEW_MIN"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): ISKEW_MIN 的当日值; 对通联真值 |截面秩相关| 0.828; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ISKEW_MIN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ISKEW_MIN, "raw", 1)


class DerIvolMin(BaseFactor):
    """通联 DER IVOL_MIN — 通联 DER 复现 (ok): IVOL_MIN 的当日值; 对通联真值 |截面秩相关| 0.977; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_IVOL_MIN"
    factor_name = "通联 DER IVOL_MIN"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): IVOL_MIN 的当日值; 对通联真值 |截面秩相关| 0.977; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_IVOL_MIN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_IVOL_MIN, "raw", 1)


class DerJumpRet(BaseFactor):
    """通联 DER JUMP_RET — 通联 DER 复现 (partial): JUMP_RET 的当日值; 对通联真值 |截面秩相关| 0.803; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_JUMP_RET"
    factor_name = "通联 DER JUMP_RET"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): JUMP_RET 的当日值; 对通联真值 |截面秩相关| 0.803; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_JUMP_RET, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_JUMP_RET, "raw", 1)


class DerLastHalfMinuteRet(BaseFactor):
    """通联 DER LAST_HALF_MINUTE_RET — 通联 DER 复现 (partial): LAST_HALF_MINUTE_RET 的当日值; 对通联真值 |截面秩相关| 0.888; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_LAST_HALF_MINUTE_RET"
    factor_name = "通联 DER LAST_HALF_MINUTE_RET"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): LAST_HALF_MINUTE_RET 的当日值; 对通联真值 |截面秩相关| 0.888; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_LAST_HALF_MINUTE_RET, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_LAST_HALF_MINUTE_RET, "raw", 1)


class DerLastMinuteRet(BaseFactor):
    """通联 DER LAST_MINUTE_RET — 通联 DER 复现 (partial): LAST_MINUTE_RET 的当日值; 对通联真值 |截面秩相关| 0.911; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_LAST_MINUTE_RET"
    factor_name = "通联 DER LAST_MINUTE_RET"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): LAST_MINUTE_RET 的当日值; 对通联真值 |截面秩相关| 0.911; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_LAST_MINUTE_RET, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_LAST_MINUTE_RET, "raw", 1)


class DerLastQuarterMinuteRet(BaseFactor):
    """通联 DER LAST_QUARTER_MINUTE_RET — 通联 DER 复现 (partial): LAST_QUARTER_MINUTE_RET 的当日值; 对通联真值 |截面秩相关| 0.876; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_LAST_QUARTER_MINUTE_RET"
    factor_name = "通联 DER LAST_QUARTER_MINUTE_RET"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): LAST_QUARTER_MINUTE_RET 的当日值; 对通联真值 |截面秩相关| 0.876; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_LAST_QUARTER_MINUTE_RET, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_LAST_QUARTER_MINUTE_RET, "raw", 1)


class DerLimitBuyLimitOr(BaseFactor):
    """通联 DER LIMIT_BUY_LIMIT_OR — 通联 DER 复现 (ok): LIMIT_BUY_LIMIT_OR 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_LIMIT_BUY_LIMIT_OR"
    factor_name = "通联 DER LIMIT_BUY_LIMIT_OR"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): LIMIT_BUY_LIMIT_OR 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_LIMIT_BUY_LIMIT_OR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_LIMIT_BUY_LIMIT_OR, "raw", 1)


class DerLms(BaseFactor):
    """通联 DER LMS — 通联 DER 复现 (ok): LMS 的当日值; 对通联真值 |截面秩相关| 0.983; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_LMS"
    factor_name = "通联 DER LMS"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): LMS 的当日值; 对通联真值 |截面秩相关| 0.983; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_LMS, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_LMS, "raw", 1)


class DerLAct(BaseFactor):
    """通联 DER L_ACT — 通联 DER 复现 (ok): L_ACT 的当日值; 对通联真值 |截面秩相关| 0.974; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_L_ACT"
    factor_name = "通联 DER L_ACT"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): L_ACT 的当日值; 对通联真值 |截面秩相关| 0.974; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_L_ACT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_L_ACT, "raw", 1)


class DerLOrderRatio(BaseFactor):
    """通联 DER L_ORDER_RATIO — 通联 DER 复现 (ok): L_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.991; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_L_ORDER_RATIO"
    factor_name = "通联 DER L_ORDER_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): L_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.991; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_L_ORDER_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_L_ORDER_RATIO, "raw", 1)


class DerMarketBuyMarketOr(BaseFactor):
    """通联 DER MARKET_BUY_MARKET_OR — 通联 DER 复现 (ok): MARKET_BUY_MARKET_OR 的当日值; 对通联真值 |截面秩相关| 0.970; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_MARKET_BUY_MARKET_OR"
    factor_name = "通联 DER MARKET_BUY_MARKET_OR"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): MARKET_BUY_MARKET_OR 的当日值; 对通联真值 |截面秩相关| 0.970; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_MARKET_BUY_MARKET_OR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_MARKET_BUY_MARKET_OR, "raw", 1)


class DerMarketBLimitBOr(BaseFactor):
    """通联 DER MARKET_B_LIMIT_B_OR — 通联 DER 复现 (ok): MARKET_B_LIMIT_B_OR 的当日值; 对通联真值 |截面秩相关| 0.977; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_MARKET_B_LIMIT_B_OR"
    factor_name = "通联 DER MARKET_B_LIMIT_B_OR"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): MARKET_B_LIMIT_B_OR 的当日值; 对通联真值 |截面秩相关| 0.977; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_MARKET_B_LIMIT_B_OR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_MARKET_B_LIMIT_B_OR, "raw", 1)


class DerMarketBLimitSOr(BaseFactor):
    """通联 DER MARKET_B_LIMIT_S_OR — 通联 DER 复现 (ok): MARKET_B_LIMIT_S_OR 的当日值; 对通联真值 |截面秩相关| 0.979; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_MARKET_B_LIMIT_S_OR"
    factor_name = "通联 DER MARKET_B_LIMIT_S_OR"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): MARKET_B_LIMIT_S_OR 的当日值; 对通联真值 |截面秩相关| 0.979; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_MARKET_B_LIMIT_S_OR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_MARKET_B_LIMIT_S_OR, "raw", 1)


class DerMarketLimitOr(BaseFactor):
    """通联 DER MARKET_LIMIT_OR — 通联 DER 复现 (ok): MARKET_LIMIT_OR 的当日值; 对通联真值 |截面秩相关| 0.985; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_MARKET_LIMIT_OR"
    factor_name = "通联 DER MARKET_LIMIT_OR"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): MARKET_LIMIT_OR 的当日值; 对通联真值 |截面秩相关| 0.985; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_MARKET_LIMIT_OR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_MARKET_LIMIT_OR, "raw", 1)


class DerMarketOr(BaseFactor):
    """通联 DER MARKET_OR — 通联 DER 复现 (ok): MARKET_OR 的当日值; 对通联真值 |截面秩相关| 0.985; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_MARKET_OR"
    factor_name = "通联 DER MARKET_OR"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): MARKET_OR 的当日值; 对通联真值 |截面秩相关| 0.985; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_MARKET_OR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_MARKET_OR, "raw", 1)


class DerMarketSLimitBOr(BaseFactor):
    """通联 DER MARKET_S_LIMIT_B_OR — 通联 DER 复现 (ok): MARKET_S_LIMIT_B_OR 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_MARKET_S_LIMIT_B_OR"
    factor_name = "通联 DER MARKET_S_LIMIT_B_OR"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): MARKET_S_LIMIT_B_OR 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_MARKET_S_LIMIT_B_OR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_MARKET_S_LIMIT_B_OR, "raw", 1)


class DerMarketSLimitSOr(BaseFactor):
    """通联 DER MARKET_S_LIMIT_S_OR — 通联 DER 复现 (ok): MARKET_S_LIMIT_S_OR 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_MARKET_S_LIMIT_S_OR"
    factor_name = "通联 DER MARKET_S_LIMIT_S_OR"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): MARKET_S_LIMIT_S_OR 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_MARKET_S_LIMIT_S_OR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_MARKET_S_LIMIT_S_OR, "raw", 1)


class DerMomL(BaseFactor):
    """通联 DER MOM_L — 通联 DER 复现 (partial): MOM_L 的当日值; 对通联真值 |截面秩相关| 0.934; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_MOM_L"
    factor_name = "通联 DER MOM_L"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): MOM_L 的当日值; 对通联真值 |截面秩相关| 0.934; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_MOM_L, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_MOM_L, "raw", 1)


class DerMAct(BaseFactor):
    """通联 DER M_ACT — 通联 DER 复现 (ok): M_ACT 的当日值; 对通联真值 |截面秩相关| 0.990; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_M_ACT"
    factor_name = "通联 DER M_ACT"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): M_ACT 的当日值; 对通联真值 |截面秩相关| 0.990; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_M_ACT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_M_ACT, "raw", 1)


class DerMOrderRatio(BaseFactor):
    """通联 DER M_ORDER_RATIO — 通联 DER 复现 (ok): M_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.990; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_M_ORDER_RATIO"
    factor_name = "通联 DER M_ORDER_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): M_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.990; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_M_ORDER_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_M_ORDER_RATIO, "raw", 1)


class DerNcv(BaseFactor):
    """通联 DER NCV — 通联 DER 复现 (partial): NCV 的当日值; 对通联真值 |截面秩相关| 0.842; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_NCV"
    factor_name = "通联 DER NCV"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): NCV 的当日值; 对通联真值 |截面秩相关| 0.842; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_NCV, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_NCV, "raw", 1)


class DerNcvGe(BaseFactor):
    """通联 DER NCV_GE — 通联 DER 复现 (ok): NCV_GE 的当日值; 对通联真值 |截面秩相关| 0.990; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_NCV_GE"
    factor_name = "通联 DER NCV_GE"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): NCV_GE 的当日值; 对通联真值 |截面秩相关| 0.990; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_NCV_GE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_NCV_GE, "raw", 1)


class DerNetActiveIntOpen(BaseFactor):
    """通联 DER NET_ACTIVE_INT_OPEN — 通联 DER 复现 (ok): NET_ACTIVE_INT_OPEN 的当日值; 对通联真值 |截面秩相关| 0.955; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_NET_ACTIVE_INT_OPEN"
    factor_name = "通联 DER NET_ACTIVE_INT_OPEN"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): NET_ACTIVE_INT_OPEN 的当日值; 对通联真值 |截面秩相关| 0.955; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_NET_ACTIVE_INT_OPEN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_NET_ACTIVE_INT_OPEN, "raw", 1)


class DerNetBuyRatioL(BaseFactor):
    """通联 DER NET_BUY_RATIO_L — 通联 DER 复现 (partial): NET_BUY_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.864; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_NET_BUY_RATIO_L"
    factor_name = "通联 DER NET_BUY_RATIO_L"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): NET_BUY_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.864; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_NET_BUY_RATIO_L, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_NET_BUY_RATIO_L, "raw", 1)


class DerNetInflowLRatio(BaseFactor):
    """通联 DER NET_INFLOW_L_RATIO — 通联 DER 复现 (partial): NET_INFLOW_L_RATIO 的当日值; 对通联真值 |截面秩相关| 0.930; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_NET_INFLOW_L_RATIO"
    factor_name = "通联 DER NET_INFLOW_L_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): NET_INFLOW_L_RATIO 的当日值; 对通联真值 |截面秩相关| 0.930; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_NET_INFLOW_L_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_NET_INFLOW_L_RATIO, "raw", 1)


class DerNetInflowLRatioL(BaseFactor):
    """通联 DER NET_INFLOW_L_RATIO_L — 通联 DER 复现 (partial): NET_INFLOW_L_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.851; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_NET_INFLOW_L_RATIO_L"
    factor_name = "通联 DER NET_INFLOW_L_RATIO_L"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): NET_INFLOW_L_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.851; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_NET_INFLOW_L_RATIO_L, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_NET_INFLOW_L_RATIO_L, "raw", 1)


class DerObcvpOri(BaseFactor):
    """通联 DER OBCVP_ORI — 通联 DER 复现 (partial): OBCVP_ORI 的当日值; 对通联真值 |截面秩相关| 0.907; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_OBCVP_ORI"
    factor_name = "通联 DER OBCVP_ORI"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): OBCVP_ORI 的当日值; 对通联真值 |截面秩相关| 0.907; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OBCVP_ORI, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OBCVP_ORI, "raw", 1)


class DerOcvp(BaseFactor):
    """通联 DER OCVP — 通联 DER 复现 (ok): OCVP 的当日值; 对通联真值 |截面秩相关| 0.967; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_OCVP"
    factor_name = "通联 DER OCVP"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): OCVP 的当日值; 对通联真值 |截面秩相关| 0.967; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OCVP, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OCVP, "raw", 1)


class DerOir(BaseFactor):
    """通联 DER OIR — 通联 DER 复现 (ok): OIR 的当日值; 对通联真值 |截面秩相关| 0.978; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_OIR"
    factor_name = "通联 DER OIR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): OIR 的当日值; 对通联真值 |截面秩相关| 0.978; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OIR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OIR, "raw", 1)


class DerOpenVolumeRate(BaseFactor):
    """通联 DER OPEN_VOLUME_RATE — 通联 DER 复现 (ok): OPEN_VOLUME_RATE 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_OPEN_VOLUME_RATE"
    factor_name = "通联 DER OPEN_VOLUME_RATE"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): OPEN_VOLUME_RATE 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OPEN_VOLUME_RATE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OPEN_VOLUME_RATE, "raw", 1)


class DerOrderConcentrate(BaseFactor):
    """通联 DER ORDER_CONCENTRATE — 通联 DER 复现 (ok): ORDER_CONCENTRATE 的当日值; 对通联真值 |截面秩相关| 0.973; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ORDER_CONCENTRATE"
    factor_name = "通联 DER ORDER_CONCENTRATE"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ORDER_CONCENTRATE 的当日值; 对通联真值 |截面秩相关| 0.973; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ORDER_CONCENTRATE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ORDER_CONCENTRATE, "raw", 1)


class DerOrderIslandBuyMu(BaseFactor):
    """通联 DER ORDER_ISLAND_BUY_MU — 通联 DER 复现 (ok): ORDER_ISLAND_BUY_MU 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ORDER_ISLAND_BUY_MU"
    factor_name = "通联 DER ORDER_ISLAND_BUY_MU"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ORDER_ISLAND_BUY_MU 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ORDER_ISLAND_BUY_MU, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ORDER_ISLAND_BUY_MU, "raw", 1)


class DerOrderIslandBuySd(BaseFactor):
    """通联 DER ORDER_ISLAND_BUY_SD — 通联 DER 复现 (ok): ORDER_ISLAND_BUY_SD 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ORDER_ISLAND_BUY_SD"
    factor_name = "通联 DER ORDER_ISLAND_BUY_SD"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ORDER_ISLAND_BUY_SD 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ORDER_ISLAND_BUY_SD, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ORDER_ISLAND_BUY_SD, "raw", 1)


class DerOrderIslandSellMu(BaseFactor):
    """通联 DER ORDER_ISLAND_SELL_MU — 通联 DER 复现 (ok): ORDER_ISLAND_SELL_MU 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_ORDER_ISLAND_SELL_MU"
    factor_name = "通联 DER ORDER_ISLAND_SELL_MU"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ORDER_ISLAND_SELL_MU 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ORDER_ISLAND_SELL_MU, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ORDER_ISLAND_SELL_MU, "raw", 1)


class DerOrderIslandSellSd(BaseFactor):
    """通联 DER ORDER_ISLAND_SELL_SD — 通联 DER 复现 (ok): ORDER_ISLAND_SELL_SD 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ORDER_ISLAND_SELL_SD"
    factor_name = "通联 DER ORDER_ISLAND_SELL_SD"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): ORDER_ISLAND_SELL_SD 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ORDER_ISLAND_SELL_SD, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ORDER_ISLAND_SELL_SD, "raw", 1)


class DerOrderRatioL(BaseFactor):
    """通联 DER ORDER_RATIO_L — 通联 DER 复现 (partial): ORDER_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.841; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_ORDER_RATIO_L"
    factor_name = "通联 DER ORDER_RATIO_L"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): ORDER_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.841; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ORDER_RATIO_L, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ORDER_RATIO_L, "raw", 1)


class DerOvernightRet(BaseFactor):
    """通联 DER OVERNIGHT_RET — 通联 DER 复现 (ok): OVERNIGHT_RET 的当日值; 对通联真值 |截面秩相关| 0.973; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_OVERNIGHT_RET"
    factor_name = "通联 DER OVERNIGHT_RET"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): OVERNIGHT_RET 的当日值; 对通联真值 |截面秩相关| 0.973; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OVERNIGHT_RET, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OVERNIGHT_RET, "raw", 1)


class DerOvp(BaseFactor):
    """通联 DER OVP — 通联 DER 复现 (ok): OVP 的当日值; 对通联真值 |截面秩相关| 0.968; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_OVP"
    factor_name = "通联 DER OVP"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): OVP 的当日值; 对通联真值 |截面秩相关| 0.968; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OVP, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OVP, "raw", 1)


class DerOvIntradayReverse(BaseFactor):
    """通联 DER OV_INTRADAY_REVERSE — 通联 DER 复现 (partial): OV_INTRADAY_REVERSE 的当日值; 对通联真值 |截面秩相关| 0.805; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_OV_INTRADAY_REVERSE"
    factor_name = "通联 DER OV_INTRADAY_REVERSE"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): OV_INTRADAY_REVERSE 的当日值; 对通联真值 |截面秩相关| 0.805; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OV_INTRADAY_REVERSE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OV_INTRADAY_REVERSE, "raw", 1)


class DerPcv(BaseFactor):
    """通联 DER PCV — 通联 DER 复现 (partial): PCV 的当日值; 对通联真值 |截面秩相关| 0.836; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_PCV"
    factor_name = "通联 DER PCV"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): PCV 的当日值; 对通联真值 |截面秩相关| 0.836; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_PCV, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_PCV, "raw", 1)


class DerPcvGe(BaseFactor):
    """通联 DER PCV_GE — 通联 DER 复现 (ok): PCV_GE 的当日值; 对通联真值 |截面秩相关| 0.990; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_PCV_GE"
    factor_name = "通联 DER PCV_GE"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): PCV_GE 的当日值; 对通联真值 |截面秩相关| 0.990; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_PCV_GE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_PCV_GE, "raw", 1)


class DerPressure(BaseFactor):
    """通联 DER PRESSURE — 通联 DER 复现 (ok): PRESSURE 的当日值; 对通联真值 |截面秩相关| 0.961; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_PRESSURE"
    factor_name = "通联 DER PRESSURE"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): PRESSURE 的当日值; 对通联真值 |截面秩相关| 0.961; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_PRESSURE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_PRESSURE, "raw", 1)


class DerPrsi(BaseFactor):
    """通联 DER PRSI — 通联 DER 复现 (ok): PRSI 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_PRSI"
    factor_name = "通联 DER PRSI"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): PRSI 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_PRSI, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_PRSI, "raw", 1)


class DerRetAm(BaseFactor):
    """通联 DER RET_AM — 通联 DER 复现 (ok): RET_AM 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_RET_AM"
    factor_name = "通联 DER RET_AM"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): RET_AM 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RET_AM, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RET_AM, "raw", 1)


class DerRetIntraday(BaseFactor):
    """通联 DER RET_INTRADAY — 通联 DER 复现 (ok): RET_INTRADAY 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_RET_INTRADAY"
    factor_name = "通联 DER RET_INTRADAY"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): RET_INTRADAY 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RET_INTRADAY, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RET_INTRADAY, "raw", 1)


class DerRetPm(BaseFactor):
    """通联 DER RET_PM — 通联 DER 复现 (ok): RET_PM 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_RET_PM"
    factor_name = "通联 DER RET_PM"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): RET_PM 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RET_PM, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RET_PM, "raw", 1)


class DerReverseVolume(BaseFactor):
    """通联 DER REVERSE_VOLUME — 通联 DER 复现 (ok): REVERSE_VOLUME 的当日值; 对通联真值 |截面秩相关| 0.951; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_REVERSE_VOLUME"
    factor_name = "通联 DER REVERSE_VOLUME"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): REVERSE_VOLUME 的当日值; 对通联真值 |截面秩相关| 0.951; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_REVERSE_VOLUME, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_REVERSE_VOLUME, "raw", 1)


class DerReverseVolumeCut(BaseFactor):
    """通联 DER REVERSE_VOLUME_CUT — 通联 DER 复现 (partial): REVERSE_VOLUME_CUT 的当日值; 对通联真值 |截面秩相关| 0.868; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_REVERSE_VOLUME_CUT"
    factor_name = "通联 DER REVERSE_VOLUME_CUT"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): REVERSE_VOLUME_CUT 的当日值; 对通联真值 |截面秩相关| 0.868; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_REVERSE_VOLUME_CUT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_REVERSE_VOLUME_CUT, "raw", 1)


class DerRkurt(BaseFactor):
    """通联 DER RKURT — 通联 DER 复现 (partial): RKURT 的当日值; 对通联真值 |截面秩相关| 0.927; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_RKURT"
    factor_name = "通联 DER RKURT"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): RKURT 的当日值; 对通联真值 |截面秩相关| 0.927; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RKURT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RKURT, "raw", 1)


class DerRlObcOrderRatio(BaseFactor):
    """通联 DER RL_OBC_ORDER_RATIO — 通联 DER 复现 (ok): RL_OBC_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.953; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_RL_OBC_ORDER_RATIO"
    factor_name = "通联 DER RL_OBC_ORDER_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): RL_OBC_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.953; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RL_OBC_ORDER_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RL_OBC_ORDER_RATIO, "raw", 1)


class DerRskew(BaseFactor):
    """通联 DER RSKEW — 通联 DER 复现 (partial): RSKEW 的当日值; 对通联真值 |截面秩相关| 0.874; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_RSKEW"
    factor_name = "通联 DER RSKEW"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): RSKEW 的当日值; 对通联真值 |截面秩相关| 0.874; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RSKEW, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RSKEW, "raw", 1)


class DerRvol(BaseFactor):
    """通联 DER RVOL — 通联 DER 复现 (ok): RVOL 的当日值; 对通联真值 |截面秩相关| 0.985; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_RVOL"
    factor_name = "通联 DER RVOL"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): RVOL 的当日值; 对通联真值 |截面秩相关| 0.985; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RVOL, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RVOL, "raw", 1)


class DerRvCorr(BaseFactor):
    """通联 DER RV_CORR — 通联 DER 复现 (ok): RV_CORR 的当日值; 对通联真值 |截面秩相关| 0.965; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_RV_CORR"
    factor_name = "通联 DER RV_CORR"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): RV_CORR 的当日值; 对通联真值 |截面秩相关| 0.965; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RV_CORR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RV_CORR, "raw", 1)


class DerSbSbBsLsBfc(BaseFactor):
    """通联 DER SB_SB_BS_LS_BFC — 通联 DER 复现 (ok): SB_SB_BS_LS_BFC 的当日值; 对通联真值 |截面秩相关| 0.989; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_SB_SB_BS_LS_BFC"
    factor_name = "通联 DER SB_SB_BS_LS_BFC"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SB_SB_BS_LS_BFC 的当日值; 对通联真值 |截面秩相关| 0.989; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SB_SB_BS_LS_BFC, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SB_SB_BS_LS_BFC, "raw", 1)


class DerSbSbSsLs(BaseFactor):
    """通联 DER SB_SB_SS_LS — 通联 DER 复现 (ok): SB_SB_SS_LS 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_SB_SB_SS_LS"
    factor_name = "通联 DER SB_SB_SS_LS"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SB_SB_SS_LS 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SB_SB_SS_LS, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SB_SB_SS_LS, "raw", 1)


class DerSellActiveRate(BaseFactor):
    """通联 DER SELL_ACTIVE_RATE — 通联 DER 复现 (ok): BUY_ACTIVE_RATE 的当日值; 对通联真值 |截面秩相关| 0.998; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_ACTIVE_RATE"
    factor_name = "通联 DER SELL_ACTIVE_RATE"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): BUY_ACTIVE_RATE 的当日值; 对通联真值 |截面秩相关| 0.998; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BUY_ACTIVE_RATE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BUY_ACTIVE_RATE, "raw", 1)


class DerSellConcentrate(BaseFactor):
    """通联 DER SELL_CONCENTRATE — 通联 DER 复现 (ok): SELL_CONCENTRATE 的当日值; 对通联真值 |截面秩相关| 0.967; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_CONCENTRATE"
    factor_name = "通联 DER SELL_CONCENTRATE"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SELL_CONCENTRATE 的当日值; 对通联真值 |截面秩相关| 0.967; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_CONCENTRATE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SELL_CONCENTRATE, "raw", 1)


class DerSellNumber(BaseFactor):
    """通联 DER SELL_NUMBER — 通联 DER 复现 (ok): SELL_NUMBER 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_NUMBER"
    factor_name = "通联 DER SELL_NUMBER"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SELL_NUMBER 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_NUMBER, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SELL_NUMBER, "raw", 1)


class DerSellPlusBuy(BaseFactor):
    """通联 DER SELL_PLUS_BUY — 通联 DER 复现 (ok): SELL_PLUS_BUY 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_PLUS_BUY"
    factor_name = "通联 DER SELL_PLUS_BUY"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SELL_PLUS_BUY 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_PLUS_BUY, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SELL_PLUS_BUY, "raw", 1)


class DerSellRatioL(BaseFactor):
    """通联 DER SELL_RATIO_L — 通联 DER 复现 (partial): SELL_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.864; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_RATIO_L"
    factor_name = "通联 DER SELL_RATIO_L"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): SELL_RATIO_L 的当日值; 对通联真值 |截面秩相关| 0.864; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_RATIO_L, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SELL_RATIO_L, "raw", 1)


class DerSellSubBuy(BaseFactor):
    """通联 DER SELL_SUB_BUY — 通联 DER 复现 (ok): SELL_SUB_BUY 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_SUB_BUY"
    factor_name = "通联 DER SELL_SUB_BUY"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SELL_SUB_BUY 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_SUB_BUY, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SELL_SUB_BUY, "raw", 1)


class DerSellTOrCp(BaseFactor):
    """通联 DER SELL_T_OR_CP — 通联 DER 复现 (ok): SELL_T_OR_CP 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_T_OR_CP"
    factor_name = "通联 DER SELL_T_OR_CP"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SELL_T_OR_CP 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_T_OR_CP, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SELL_T_OR_CP, "raw", 1)


class DerSellTOrOp1(BaseFactor):
    """通联 DER SELL_T_OR_OP1 — 通联 DER 复现 (ok): SELL_T_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_T_OR_OP1"
    factor_name = "通联 DER SELL_T_OR_OP1"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SELL_T_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_T_OR_OP1, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SELL_T_OR_OP1, "raw", 1)


class DerSellTOrOp2(BaseFactor):
    """通联 DER SELL_T_OR_OP2 — 通联 DER 复现 (ok): SELL_T_OR_OP2 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_T_OR_OP2"
    factor_name = "通联 DER SELL_T_OR_OP2"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SELL_T_OR_OP2 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_T_OR_OP2, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SELL_T_OR_OP2, "raw", 1)


class DerSellWOrOp1(BaseFactor):
    """通联 DER SELL_W_OR_OP1 — 通联 DER 复现 (ok): SELL_W_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_SELL_W_OR_OP1"
    factor_name = "通联 DER SELL_W_OR_OP1"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SELL_W_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SELL_W_OR_OP1, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SELL_W_OR_OP1, "raw", 1)


class DerShortBLongS1p0(BaseFactor):
    """通联 DER SHORT_B_LONG_S_1P0 — 通联 DER 复现 (ok): SHORT_B_LONG_S_1P0 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_SHORT_B_LONG_S_1P0"
    factor_name = "通联 DER SHORT_B_LONG_S_1P0"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): SHORT_B_LONG_S_1P0 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_SHORT_B_LONG_S_1P0, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_SHORT_B_LONG_S_1P0, "raw", 1)


class DerStageOneCommission(BaseFactor):
    """通联 DER STAGE_ONE_COMMISSION — 通联 DER 复现 (partial): STAGE_ONE_COMMISSION 的当日值; 对通联真值 |截面秩相关| 0.834; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_STAGE_ONE_COMMISSION"
    factor_name = "通联 DER STAGE_ONE_COMMISSION"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): STAGE_ONE_COMMISSION 的当日值; 对通联真值 |截面秩相关| 0.834; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_STAGE_ONE_COMMISSION, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_STAGE_ONE_COMMISSION, "raw", 1)


class DerStageOneDownLimit(BaseFactor):
    """通联 DER STAGE_ONE_DOWN_LIMIT — 通联 DER 复现 (ok): STAGE_ONE_DOWN_LIMIT 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_STAGE_ONE_DOWN_LIMIT"
    factor_name = "通联 DER STAGE_ONE_DOWN_LIMIT"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): STAGE_ONE_DOWN_LIMIT 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_STAGE_ONE_DOWN_LIMIT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_STAGE_ONE_DOWN_LIMIT, "raw", 1)


class DerStageOneRet(BaseFactor):
    """通联 DER STAGE_ONE_RET — 通联 DER 复现 (ok): STAGE_ONE_RET 的当日值; 对通联真值 |截面秩相关| 0.993; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_STAGE_ONE_RET"
    factor_name = "通联 DER STAGE_ONE_RET"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): STAGE_ONE_RET 的当日值; 对通联真值 |截面秩相关| 0.993; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_STAGE_ONE_RET, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_STAGE_ONE_RET, "raw", 1)


class DerStageOneUpLimit(BaseFactor):
    """通联 DER STAGE_ONE_UP_LIMIT — 通联 DER 复现 (ok): STAGE_ONE_UP_LIMIT 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_STAGE_ONE_UP_LIMIT"
    factor_name = "通联 DER STAGE_ONE_UP_LIMIT"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): STAGE_ONE_UP_LIMIT 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_STAGE_ONE_UP_LIMIT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_STAGE_ONE_UP_LIMIT, "raw", 1)


class DerStageTwoClose(BaseFactor):
    """通联 DER STAGE_TWO_CLOSE — 通联 DER 复现 (ok): STAGE_TWO_CLOSE 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_STAGE_TWO_CLOSE"
    factor_name = "通联 DER STAGE_TWO_CLOSE"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): STAGE_TWO_CLOSE 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_STAGE_TWO_CLOSE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_STAGE_TWO_CLOSE, "raw", 1)


class DerStageTwoCommission(BaseFactor):
    """通联 DER STAGE_TWO_COMMISSION — 通联 DER 复现 (partial): STAGE_TWO_COMMISSION 的当日值; 对通联真值 |截面秩相关| 0.813; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_STAGE_TWO_COMMISSION"
    factor_name = "通联 DER STAGE_TWO_COMMISSION"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): STAGE_TWO_COMMISSION 的当日值; 对通联真值 |截面秩相关| 0.813; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_STAGE_TWO_COMMISSION, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_STAGE_TWO_COMMISSION, "raw", 1)


class DerStageTwoLastUp(BaseFactor):
    """通联 DER STAGE_TWO_LAST_UP — 通联 DER 复现 (partial): STAGE_TWO_LAST_UP 的当日值; 对通联真值 |截面秩相关| 0.834; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_STAGE_TWO_LAST_UP"
    factor_name = "通联 DER STAGE_TWO_LAST_UP"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): STAGE_TWO_LAST_UP 的当日值; 对通联真值 |截面秩相关| 0.834; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_STAGE_TWO_LAST_UP, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_STAGE_TWO_LAST_UP, "raw", 1)


class DerStageTwoLeaveRatio(BaseFactor):
    """通联 DER STAGE_TWO_LEAVE_RATIO — 通联 DER 复现 (ok): STAGE_TWO_LEAVE_RATIO 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_STAGE_TWO_LEAVE_RATIO"
    factor_name = "通联 DER STAGE_TWO_LEAVE_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): STAGE_TWO_LEAVE_RATIO 的当日值; 对通联真值 |截面秩相关| 0.986; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_STAGE_TWO_LEAVE_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_STAGE_TWO_LEAVE_RATIO, "raw", 1)


class DerStageTwoRet(BaseFactor):
    """通联 DER STAGE_TWO_RET — 通联 DER 复现 (partial): STAGE_TWO_RET 的当日值; 对通联真值 |截面秩相关| 0.916; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_STAGE_TWO_RET"
    factor_name = "通联 DER STAGE_TWO_RET"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): STAGE_TWO_RET 的当日值; 对通联真值 |截面秩相关| 0.916; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_STAGE_TWO_RET, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_STAGE_TWO_RET, "raw", 1)


class DerSAct(BaseFactor):
    """通联 DER S_ACT — 通联 DER 复现 (ok): S_ACT 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_S_ACT"
    factor_name = "通联 DER S_ACT"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): S_ACT 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_S_ACT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_S_ACT, "raw", 1)


class DerSOrderRatio(BaseFactor):
    """通联 DER S_ORDER_RATIO — 通联 DER 复现 (ok): S_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.995; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_S_ORDER_RATIO"
    factor_name = "通联 DER S_ORDER_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): S_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.995; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_S_ORDER_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_S_ORDER_RATIO, "raw", 1)


class DerTcv(BaseFactor):
    """通联 DER TCV — 通联 DER 复现 (ok): TCV 的当日值; 对通联真值 |截面秩相关| 0.991; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TCV"
    factor_name = "通联 DER TCV"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TCV 的当日值; 对通联真值 |截面秩相关| 0.991; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TCV, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TCV, "raw", 1)


class DerTcvL(BaseFactor):
    """通联 DER TCV_L — 通联 DER 复现 (ok): TCV_L 的当日值; 对通联真值 |截面秩相关| 0.995; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TCV_L"
    factor_name = "通联 DER TCV_L"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TCV_L 的当日值; 对通联真值 |截面秩相关| 0.995; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TCV_L, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TCV_L, "raw", 1)


class DerTox(BaseFactor):
    """通联 DER TOX — 通联 DER 复现 (partial): TOX 的当日值; 对通联真值 |截面秩相关| 0.928; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_TOX"
    factor_name = "通联 DER TOX"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): TOX 的当日值; 对通联真值 |截面秩相关| 0.928; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TOX, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TOX, "raw", 1)


class DerTradeCbuyRatio(BaseFactor):
    """通联 DER TRADE_CBUY_RATIO — 通联 DER 复现 (ok): TRADE_CBUY_RATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_TRADE_CBUY_RATIO"
    factor_name = "通联 DER TRADE_CBUY_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TRADE_CBUY_RATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRADE_CBUY_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRADE_CBUY_RATIO, "raw", 1)


class DerTradeCratio(BaseFactor):
    """通联 DER TRADE_CRATIO — 通联 DER 复现 (ok): TRADE_CRATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_TRADE_CRATIO"
    factor_name = "通联 DER TRADE_CRATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TRADE_CRATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRADE_CRATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRADE_CRATIO, "raw", 1)


class DerTradeCsellRatio(BaseFactor):
    """通联 DER TRADE_CSELL_RATIO — 通联 DER 复现 (ok): TRADE_CSELL_RATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_TRADE_CSELL_RATIO"
    factor_name = "通联 DER TRADE_CSELL_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TRADE_CSELL_RATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRADE_CSELL_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRADE_CSELL_RATIO, "raw", 1)


class DerTradeImbFollow(BaseFactor):
    """通联 DER TRADE_IMB_FOLLOW — 通联 DER 复现 (ok): TRADE_IMB_FOLLOW 的当日值; 对通联真值 |截面秩相关| 0.957; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_TRADE_IMB_FOLLOW"
    factor_name = "通联 DER TRADE_IMB_FOLLOW"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TRADE_IMB_FOLLOW 的当日值; 对通联真值 |截面秩相关| 0.957; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRADE_IMB_FOLLOW, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRADE_IMB_FOLLOW, "raw", 1)


class DerTradeImbIsolate(BaseFactor):
    """通联 DER TRADE_IMB_ISOLATE — 通联 DER 复现 (ok): TRADE_IMB_ISOLATE 的当日值; 对通联真值 |截面秩相关| 0.982; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_TRADE_IMB_ISOLATE"
    factor_name = "通联 DER TRADE_IMB_ISOLATE"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TRADE_IMB_ISOLATE 的当日值; 对通联真值 |截面秩相关| 0.982; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRADE_IMB_ISOLATE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRADE_IMB_ISOLATE, "raw", 1)


class DerTrajLiq(BaseFactor):
    """通联 DER TRAJ_LIQ — 通联 DER 复现 (partial): TRAJ_LIQ 的当日值; 对通联真值 |截面秩相关| 0.860; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_TRAJ_LIQ"
    factor_name = "通联 DER TRAJ_LIQ"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): TRAJ_LIQ 的当日值; 对通联真值 |截面秩相关| 0.860; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRAJ_LIQ, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRAJ_LIQ, "raw", 1)


class DerTrajLiq1(BaseFactor):
    """通联 DER TRAJ_LIQ_1 — 通联 DER 复现 (ok): TRAJ_LIQ_1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_TRAJ_LIQ_1"
    factor_name = "通联 DER TRAJ_LIQ_1"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TRAJ_LIQ_1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRAJ_LIQ_1, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRAJ_LIQ_1, "raw", 1)


class DerTrkurt(BaseFactor):
    """通联 DER TRKURT — 通联 DER 复现 (ok): TRKURT 的当日值; 对通联真值 |截面秩相关| 0.992; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TRKURT"
    factor_name = "通联 DER TRKURT"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TRKURT 的当日值; 对通联真值 |截面秩相关| 0.992; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRKURT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRKURT, "raw", 1)


class DerTrskew(BaseFactor):
    """通联 DER TRSKEW — 通联 DER 复现 (ok): TRSKEW 的当日值; 对通联真值 |截面秩相关| 0.953; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TRSKEW"
    factor_name = "通联 DER TRSKEW"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TRSKEW 的当日值; 对通联真值 |截面秩相关| 0.953; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRSKEW, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRSKEW, "raw", 1)


class DerTrvol(BaseFactor):
    """通联 DER TRVOL — 通联 DER 复现 (ok): TRVOL 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TRVOL"
    factor_name = "通联 DER TRVOL"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TRVOL 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRVOL, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRVOL, "raw", 1)


class DerTr0h(BaseFactor):
    """通联 DER TR_0H — 通联 DER 复现 (ok): TR_0H 的当日值; 对通联真值 |截面秩相关| 0.985; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TR_0H"
    factor_name = "通联 DER TR_0H"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TR_0H 的当日值; 对通联真值 |截面秩相关| 0.985; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_0H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_0H, "raw", 1)


class DerTr1h(BaseFactor):
    """通联 DER TR_1H — 通联 DER 复现 (ok): TR_1H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TR_1H"
    factor_name = "通联 DER TR_1H"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TR_1H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_1H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_1H, "raw", 1)


class DerTr2h(BaseFactor):
    """通联 DER TR_2H — 通联 DER 复现 (ok): TR_2H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TR_2H"
    factor_name = "通联 DER TR_2H"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TR_2H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_2H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_2H, "raw", 1)


class DerTr3h(BaseFactor):
    """通联 DER TR_3H — 通联 DER 复现 (ok): TR_3H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TR_3H"
    factor_name = "通联 DER TR_3H"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TR_3H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_3H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_3H, "raw", 1)


class DerTr4h(BaseFactor):
    """通联 DER TR_4H — 通联 DER 复现 (ok): TR_4H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TR_4H"
    factor_name = "通联 DER TR_4H"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TR_4H 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_4H, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_4H, "raw", 1)


class DerTrIntraday(BaseFactor):
    """通联 DER TR_INTRADAY — 通联 DER 复现 (ok): TR_INTRADAY 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TR_INTRADAY"
    factor_name = "通联 DER TR_INTRADAY"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TR_INTRADAY 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_INTRADAY, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_INTRADAY, "raw", 1)


class DerTrYesterday(BaseFactor):
    """通联 DER TR_YESTERDAY — 通联 DER 复现 (ok): TR_YESTERDAY 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_TR_YESTERDAY"
    factor_name = "通联 DER TR_YESTERDAY"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): TR_YESTERDAY 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_YESTERDAY, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_YESTERDAY, "raw", 1)


class DerTOrCp(BaseFactor):
    """通联 DER T_OR_CP — 通联 DER 复现 (ok): T_OR_CP 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_T_OR_CP"
    factor_name = "通联 DER T_OR_CP"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): T_OR_CP 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_T_OR_CP, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_T_OR_CP, "raw", 1)


class DerTOrOp1(BaseFactor):
    """通联 DER T_OR_OP1 — 通联 DER 复现 (ok): T_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_T_OR_OP1"
    factor_name = "通联 DER T_OR_OP1"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): T_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_T_OR_OP1, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_T_OR_OP1, "raw", 1)


class DerTOrOp2(BaseFactor):
    """通联 DER T_OR_OP2 — 通联 DER 复现 (ok): T_OR_OP2 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_T_OR_OP2"
    factor_name = "通联 DER T_OR_OP2"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): T_OR_OP2 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_T_OR_OP2, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_T_OR_OP2, "raw", 1)


class DerUpLimit(BaseFactor):
    """通联 DER UP_LIMIT — 通联 DER 复现 (ok): UP_LIMIT 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_UP_LIMIT"
    factor_name = "通联 DER UP_LIMIT"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): UP_LIMIT 的当日值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_UP_LIMIT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_UP_LIMIT, "raw", 1)


class DerUpVolRatio(BaseFactor):
    """通联 DER UP_VOL_RATIO — 通联 DER 复现 (partial): UP_VOL_RATIO 的当日值; 对通联真值 |截面秩相关| 0.925; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_UP_VOL_RATIO"
    factor_name = "通联 DER UP_VOL_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): UP_VOL_RATIO 的当日值; 对通联真值 |截面秩相关| 0.925; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_UP_VOL_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_UP_VOL_RATIO, "raw", 1)


class DerVkurt(BaseFactor):
    """通联 DER VKURT — 通联 DER 复现 (ok): VKURT 的当日值; 对通联真值 |截面秩相关| 0.995; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VKURT"
    factor_name = "通联 DER VKURT"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): VKURT 的当日值; 对通联真值 |截面秩相关| 0.995; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VKURT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VKURT, "raw", 1)


class DerVoi(BaseFactor):
    """通联 DER VOI — 通联 DER 复现 (partial): VOI 的当日值; 对通联真值 |截面秩相关| 0.895; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VOI"
    factor_name = "通联 DER VOI"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): VOI 的当日值; 对通联真值 |截面秩相关| 0.895; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VOI, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VOI, "raw", 1)


class DerVolumePeakCount(BaseFactor):
    """通联 DER VOLUME_PEAK_COUNT — 通联 DER 复现 (ok): VOLUME_PEAK_COUNT 的当日值; 对通联真值 |截面秩相关| 0.957; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_VOLUME_PEAK_COUNT"
    factor_name = "通联 DER VOLUME_PEAK_COUNT"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): VOLUME_PEAK_COUNT 的当日值; 对通联真值 |截面秩相关| 0.957; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VOLUME_PEAK_COUNT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VOLUME_PEAK_COUNT, "raw", 1)


class DerVolumeRatio(BaseFactor):
    """通联 DER VOLUME_RATIO — 通联 DER 复现 (ok): VOLUME_RATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VOLUME_RATIO"
    factor_name = "通联 DER VOLUME_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): VOLUME_RATIO 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VOLUME_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VOLUME_RATIO, "raw", 1)


class DerVolumeRatioAuction(BaseFactor):
    """通联 DER VOLUME_RATIO_AUCTION — 通联 DER 复现 (ok): VOLUME_RATIO_AUCTION 的当日值; 对通联真值 |截面秩相关| 0.951; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VOLUME_RATIO_AUCTION"
    factor_name = "通联 DER VOLUME_RATIO_AUCTION"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): VOLUME_RATIO_AUCTION 的当日值; 对通联真值 |截面秩相关| 0.951; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VOLUME_RATIO_AUCTION, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VOLUME_RATIO_AUCTION, "raw", 1)


class DerVvol(BaseFactor):
    """通联 DER VVOL — 通联 DER 复现 (ok): VVOL 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VVOL"
    factor_name = "通联 DER VVOL"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): VVOL 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VVOL, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VVOL, "raw", 1)


class DerVwap1d(BaseFactor):
    """通联 DER VWAP_1D — 通联 DER 复现 (ok): VWAP_1D 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VWAP_1D"
    factor_name = "通联 DER VWAP_1D"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): VWAP_1D 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VWAP_1D, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VWAP_1D, "raw", 1)


class DerVwce(BaseFactor):
    """通联 DER VWCE — 通联 DER 复现 (ok): VWCE 的当日值; 对通联真值 |截面秩相关| 0.991; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VWCE"
    factor_name = "通联 DER VWCE"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): VWCE 的当日值; 对通联真值 |截面秩相关| 0.991; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VWCE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VWCE, "raw", 1)


class DerVwcr(BaseFactor):
    """通联 DER VWCR — 通联 DER 复现 (ok): VWCR 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VWCR"
    factor_name = "通联 DER VWCR"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): VWCR 的当日值; 对通联真值 |截面秩相关| 0.997; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VWCR, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VWCR, "raw", 1)


class DerVwcs(BaseFactor):
    """通联 DER VWCS — 通联 DER 复现 (partial): VWCS 的当日值; 对通联真值 |截面秩相关| 0.844; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VWCS"
    factor_name = "通联 DER VWCS"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): VWCS 的当日值; 对通联真值 |截面秩相关| 0.844; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VWCS, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VWCS, "raw", 1)


class DerVwpin(BaseFactor):
    """通联 DER VWPIN — 通联 DER 复现 (partial): VWPIN 的当日值; 对通联真值 |截面秩相关| 0.927; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VWPIN"
    factor_name = "通联 DER VWPIN"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): VWPIN 的当日值; 对通联真值 |截面秩相关| 0.927; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VWPIN, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VWPIN, "raw", 1)


class DerVwte(BaseFactor):
    """通联 DER VWTE — 通联 DER 复现 (ok): VWTE 的当日值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_VWTE"
    factor_name = "通联 DER VWTE"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): VWTE 的当日值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VWTE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VWTE, "raw", 1)


class DerWeightedPrice(BaseFactor):
    """通联 DER WEIGHTED_PRICE — 通联 DER 复现 (ok): WEIGHTED_PRICE 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_WEIGHTED_PRICE"
    factor_name = "通联 DER WEIGHTED_PRICE"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): WEIGHTED_PRICE 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_WEIGHTED_PRICE, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_WEIGHTED_PRICE, "raw", 1)


class DerWOrOp1(BaseFactor):
    """通联 DER W_OR_OP1 — 通联 DER 复现 (ok): W_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_W_OR_OP1"
    factor_name = "通联 DER W_OR_OP1"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): W_OR_OP1 的当日值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_W_OR_OP1, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_W_OR_OP1, "raw", 1)


class DerXlsOrderRatio(BaseFactor):
    """通联 DER XLS_ORDER_RATIO — 通联 DER 复现 (ok): XLS_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DER_XLS_ORDER_RATIO"
    factor_name = "通联 DER XLS_ORDER_RATIO"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (ok): XLS_ORDER_RATIO 的当日值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_XLS_ORDER_RATIO, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_XLS_ORDER_RATIO, "raw", 1)


class DerXAct(BaseFactor):
    """通联 DER X_ACT — 通联 DER 复现 (partial): X_ACT 的当日值; 对通联真值 |截面秩相关| 0.936; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DER_X_ACT"
    factor_name = "通联 DER X_ACT"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 DER 复现 (partial): X_ACT 的当日值; 对通联真值 |截面秩相关| 0.936; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_X_ACT, window=1),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_X_ACT, "raw", 1)


class AmpStd(BaseFactor):
    """振幅波动 — 通联 H2L 复现 (ok): AMP_VOLATILITY 的20 日样本标准差; 对通联真值 |截面秩相关| 0.969; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "AMP_STD"
    factor_name = "振幅波动"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): AMP_VOLATILITY 的20 日样本标准差; 对通联真值 |截面秩相关| 0.969; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_AMP_VOLATILITY, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_AMP_VOLATILITY, "std", 10)


class Aovp5min10d(BaseFactor):
    """开盘后5min成交量占比 — 通联 H2L 复现 (ok): D_AOVP5 的10 日均值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "AOVP_5MIN_10D"
    factor_name = "开盘后5min成交量占比"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): D_AOVP5 的10 日均值; 对通联真值 |截面秩相关| 1.000; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_AOVP5, window=10),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_AOVP5, "mean", 5)


class ApdStd(BaseFactor):
    """成交笔数波动 — 通联 H2L 复现 (ok): D_N_SD 的20 日变异系数; 对通联真值 |截面秩相关| 0.997; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "APD_STD"
    factor_name = "成交笔数波动"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): D_N_SD 的20 日变异系数; 对通联真值 |截面秩相关| 0.997; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_N_SD, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_N_SD, "cv", 10)


class Arpp(BaseFactor):
    """基于时间尺度度量的日内买卖压 — 通联 H2L 复现 (ok): ARPP_1D 的20 日均值; 对通联真值 |截面秩相关| 0.994; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "ARPP"
    factor_name = "基于时间尺度度量的日内买卖压"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): ARPP_1D 的20 日均值; 对通联真值 |截面秩相关| 0.994; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ARPP_1D, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ARPP_1D, "mean", 10)


class Bcvp15min(BaseFactor):
    """收盘前15min成交量占比 — 通联 H2L 复现 (ok): BCVP15MIN 的20 日均值; 对通联真值 |截面秩相关| 0.970; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "BCVP_15MIN"
    factor_name = "收盘前15min成交量占比"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): BCVP15MIN 的20 日均值; 对通联真值 |截面秩相关| 0.970; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BCVP15MIN, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BCVP15MIN, "mean", 10)


class Bcvp5min(BaseFactor):
    """收盘前5min成交量占比 — 通联 H2L 复现 (ok): BCVP 的20 日均值; 对通联真值 |截面秩相关| 0.982; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "BCVP_5MIN"
    factor_name = "收盘前5min成交量占比"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): BCVP 的20 日均值; 对通联真值 |截面秩相关| 0.982; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_BCVP, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_BCVP, "mean", 10)


class BuyIlliq(BaseFactor):
    """买单非流动性 — 通联 H2L 复现 (partial): D_AMIHUD 的40 日均值; 对通联真值 |截面秩相关| 0.938; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "BUY_ILLIQ"
    factor_name = "买单非流动性"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): D_AMIHUD 的40 日均值; 对通联真值 |截面秩相关| 0.938; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_AMIHUD, window=40),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_AMIHUD, "mean", 20)


class Cdpp(BaseFactor):
    """价格单差分相关合成 — 通联 H2L 复现 (partial): DP_POS_P_CORR 的(减去 DP_NEG_P_CORR) 的 20 日均值; 对通联真值 |截面秩相关| 0.863; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "CDPP"
    factor_name = "价格单差分相关合成"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): DP_POS_P_CORR 的(减去 DP_NEG_P_CORR) 的 20 日均值; 对通联真值 |截面秩相关| 0.863; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DP_POS_P_CORR, window=20), Dependency(MX_DP_NEG_P_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _diffmean(data, MX_DP_POS_P_CORR, (MX_DP_NEG_P_CORR,), 20)


class CorrVpl(BaseFactor):
    """大成交量下量价相关性 — 通联 H2L 复现 (partial): D_CORR_VPL 的20 日均值; 对通联真值 |截面秩相关| 0.869; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "CORR_VPL"
    factor_name = "大成交量下量价相关性"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): D_CORR_VPL 的20 日均值; 对通联真值 |截面秩相关| 0.869; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_CORR_VPL, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_CORR_VPL, "mean", 10)


class Ddp(BaseFactor):
    """分钟加权上行波动占比 — 通联 H2L 复现 (partial): VWAP_1D 的20 日均值; 对通联真值 |截面秩相关| 0.877; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DDP"
    factor_name = "分钟加权上行波动占比"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): VWAP_1D 的20 日均值; 对通联真值 |截面秩相关| 0.877; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VWAP_1D, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VWAP_1D, "mean", 10)


class DpnDpnCorr(BaseFactor):
    """价格双差分同负相关 — 通联 H2L 复现 (partial): DP_NEG_DP_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.854; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DPN_DPN_CORR"
    factor_name = "价格双差分同负相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): DP_NEG_DP_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.854; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DP_NEG_DP_NEG_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DP_NEG_DP_NEG_CORR, "mean", 10)


class DppDppCorr(BaseFactor):
    """价格双差分同正相关 — 通联 H2L 复现 (partial): DP_POS_DP_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.869; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DPP_DPP_CORR"
    factor_name = "价格双差分同正相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): DP_POS_DP_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.869; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DP_POS_DP_POS_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DP_POS_DP_POS_CORR, "mean", 10)


class DvnDpnCorr(BaseFactor):
    """先量后价双差分同负相关 — 通联 H2L 复现 (ok): DV_NEG_DP_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.962; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DVN_DPN_CORR"
    factor_name = "先量后价双差分同负相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): DV_NEG_DP_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.962; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_DP_NEG_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_DP_NEG_CORR, "mean", 10)


class DvnDppCorr(BaseFactor):
    """先量后价双差分负正相关 — 通联 H2L 复现 (ok): DV_NEG_DP_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.954; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DVN_DPP_CORR"
    factor_name = "先量后价双差分负正相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): DV_NEG_DP_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.954; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_DP_POS_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_DP_POS_CORR, "mean", 10)


class DvnDvnCorr(BaseFactor):
    """成交量双差分同负相关 — 通联 H2L 复现 (ok): DV_NEG_DV_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.960; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DVN_DVN_CORR"
    factor_name = "成交量双差分同负相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): DV_NEG_DV_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.960; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_DV_NEG_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_DV_NEG_CORR, "mean", 10)


class DvnDvpCorr(BaseFactor):
    """成交量双差分负正相关 — 通联 H2L 复现 (ok): DV_NEG_DV_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.992; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DVN_DVP_CORR"
    factor_name = "成交量双差分负正相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): DV_NEG_DV_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.992; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_DV_POS_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_DV_POS_CORR, "mean", 10)


class DvnVCorr(BaseFactor):
    """成交量单差分负相关 — 通联 H2L 复现 (ok): DV_NEG_V_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.994; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DVN_V_CORR"
    factor_name = "成交量单差分负相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): DV_NEG_V_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.994; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_NEG_V_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_NEG_V_CORR, "mean", 10)


class DvpDpnCorr(BaseFactor):
    """先量后价双差分正负相关 — 通联 H2L 复现 (partial): DV_POS_DP_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.880; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "DVP_DPN_CORR"
    factor_name = "先量后价双差分正负相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): DV_POS_DP_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.880; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_DP_NEG_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_DP_NEG_CORR, "mean", 10)


class DvpDppCorr(BaseFactor):
    """先量后价双差分同正相关 — 通联 H2L 复现 (partial): DV_POS_DP_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.863; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DVP_DPP_CORR"
    factor_name = "先量后价双差分同正相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): DV_POS_DP_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.863; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_DP_POS_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_DP_POS_CORR, "mean", 10)


class DvpDvnCorr(BaseFactor):
    """成交量双差分正负相关 — 通联 H2L 复现 (ok): DV_POS_DV_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.972; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DVP_DVN_CORR"
    factor_name = "成交量双差分正负相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): DV_POS_DV_NEG_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.972; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_DV_NEG_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_DV_NEG_CORR, "mean", 10)


class DvpDvpCorr(BaseFactor):
    """成交量双差分同正相关 — 通联 H2L 复现 (ok): DV_POS_DV_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.958; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DVP_DVP_CORR"
    factor_name = "成交量双差分同正相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): DV_POS_DV_POS_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.958; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_DV_POS_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_DV_POS_CORR, "mean", 10)


class DvpVCorr(BaseFactor):
    """成交量单差分正相关 — 通联 H2L 复现 (ok): DV_POS_V_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.958; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "DVP_V_CORR"
    factor_name = "成交量单差分正相关"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): DV_POS_V_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.958; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_DV_POS_V_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_DV_POS_V_CORR, "mean", 10)


class GmmMean(BaseFactor):
    """分钟收益率短期跳价均值 — 通联 H2L 复现 (ok): D_R_MEAN 的20 日均值; 对通联真值 |截面秩相关| 0.954; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "GMM_MEAN"
    factor_name = "分钟收益率短期跳价均值"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): D_R_MEAN 的20 日均值; 对通联真值 |截面秩相关| 0.954; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_R_MEAN, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_R_MEAN, "mean", 10)


class Illiq(BaseFactor):
    """K线最短路径非流动性 — 通联 H2L 复现 (partial): TRAJ_LIQ_1 的20 日均值; 对通联真值 |截面秩相关| 0.874; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "ILLIQ"
    factor_name = "K线最短路径非流动性"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): TRAJ_LIQ_1 的20 日均值; 对通联真值 |截面秩相关| 0.874; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRAJ_LIQ_1, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRAJ_LIQ_1, "mean", 10)


class IntRet(BaseFactor):
    """日内收益 — 通联 H2L 复现 (ok): RET_INTRADAY 的20 日均值; 对通联真值 |截面秩相关| 0.978; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "INT_RET"
    factor_name = "日内收益"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): RET_INTRADAY 的20 日均值; 对通联真值 |截面秩相关| 0.978; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RET_INTRADAY, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RET_INTRADAY, "mean", 10)


class IntRet1h(BaseFactor):
    """第1小时收益率 — 通联 H2L 复现 (ok): INTRADAY_MOMENTUM_1H 的20 日均值; 对通联真值 |截面秩相关| 0.970; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "INT_RET_1H"
    factor_name = "第1小时收益率"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): INTRADAY_MOMENTUM_1H 的20 日均值; 对通联真值 |截面秩相关| 0.970; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_1H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_1H, "mean", 10)


class IntRet2h(BaseFactor):
    """第2小时收益率 — 通联 H2L 复现 (ok): INTRADAY_MOMENTUM_2H 的20 日均值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "INT_RET_2H"
    factor_name = "第2小时收益率"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): INTRADAY_MOMENTUM_2H 的20 日均值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_2H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_2H, "mean", 10)


class IntRet3h(BaseFactor):
    """第3小时收益率 — 通联 H2L 复现 (ok): INTRADAY_MOMENTUM_3H 的20 日均值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "INT_RET_3H"
    factor_name = "第3小时收益率"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): INTRADAY_MOMENTUM_3H 的20 日均值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_3H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_3H, "mean", 10)


class IntRet4h(BaseFactor):
    """第4小时收益率 — 通联 H2L 复现 (ok): INTRADAY_MOMENTUM_4H 的20 日均值; 对通联真值 |截面秩相关| 0.991; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "INT_RET_4H"
    factor_name = "第4小时收益率"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): INTRADAY_MOMENTUM_4H 的20 日均值; 对通联真值 |截面秩相关| 0.991; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_4H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_4H, "mean", 10)


class IntRetDe1(BaseFactor):
    """剥离开盘30分钟的收益 — 通联 H2L 复现 (ok): IMPROVED_REVERSE 的20 日均值; 对通联真值 |截面秩相关| 0.994; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "INT_RET_DE1"
    factor_name = "剥离开盘30分钟的收益"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): IMPROVED_REVERSE 的20 日均值; 对通联真值 |截面秩相关| 0.994; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_IMPROVED_REVERSE, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_IMPROVED_REVERSE, "mean", 10)


class MildRet1h(BaseFactor):
    """早盘温和收益 — 通联 H2L 复现 (partial): INTRADAY_MOMENTUM_1H 的20 日样本标准差; 对通联真值 |截面秩相关| 0.805; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MILD_RET_1H"
    factor_name = "早盘温和收益"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): INTRADAY_MOMENTUM_1H 的20 日样本标准差; 对通联真值 |截面秩相关| 0.805; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_1H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_1H, "std", 10)


class MintvalMte(BaseFactor):
    """主力交易情绪 — 通联 H2L 复现 (ok): D_MTE 的20 日均值; 对通联真值 |截面秩相关| 0.974; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MINTVAL_MTE"
    factor_name = "主力交易情绪"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): D_MTE 的20 日均值; 对通联真值 |截面秩相关| 0.974; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_MTE, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_MTE, "mean", 10)


class MintvalMts(BaseFactor):
    """主力交易强度 — 通联 H2L 复现 (ok): D_MTS 的20 日均值; 对通联真值 |截面秩相关| 0.964; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "MINTVAL_MTS"
    factor_name = "主力交易强度"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): D_MTS 的20 日均值; 对通联真值 |截面秩相关| 0.964; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_MTS, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_MTS, "mean", 10)


class MintvalQua(BaseFactor):
    """分钟平均交易额分位数 — 通联 H2L 复现 (partial): D_APT_Q50_MEAN 的20 日均值; 对通联真值 |截面秩相关| 0.876; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MINTVAL_QUA"
    factor_name = "分钟平均交易额分位数"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): D_APT_Q50_MEAN 的20 日均值; 对通联真值 |截面秩相关| 0.876; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_APT_Q50_MEAN, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_APT_Q50_MEAN, "mean", 10)


class MinBeta(BaseFactor):
    """日内BETA — 通联 H2L 复现 (ok): INTRADAY_BETA 的20 日均值; 对通联真值 |截面秩相关| 0.982; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_BETA"
    factor_name = "日内BETA"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): INTRADAY_BETA 的20 日均值; 对通联真值 |截面秩相关| 0.982; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_BETA, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_BETA, "mean", 10)


class MinIretKurtStd(BaseFactor):
    """分钟特质收益峰度稳定性 — 通联 H2L 复现 (partial): RKURT 的20 日样本标准差; 对通联真值 |截面秩相关| 0.908; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_IRET_KURT_STD"
    factor_name = "分钟特质收益峰度稳定性"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): RKURT 的20 日样本标准差; 对通联真值 |截面秩相关| 0.908; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RKURT, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RKURT, "std", 10)


class MinIretSkewAve(BaseFactor):
    """分钟特质收益偏度 — 通联 H2L 复现 (partial): D_ISKEW_CO 的20 日均值; 对通联真值 |截面秩相关| 0.865; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_IRET_SKEW_AVE"
    factor_name = "分钟特质收益偏度"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): D_ISKEW_CO 的20 日均值; 对通联真值 |截面秩相关| 0.865; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_ISKEW_CO, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_ISKEW_CO, "mean", 10)


class MinIretSkewStd(BaseFactor):
    """分钟特质收益偏度稳定性 — 通联 H2L 复现 (partial): IKURT_MIN 的20 日样本标准差; 对通联真值 |截面秩相关| 0.900; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_IRET_SKEW_STD"
    factor_name = "分钟特质收益偏度稳定性"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): IKURT_MIN 的20 日样本标准差; 对通联真值 |截面秩相关| 0.900; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_IKURT_MIN, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_IKURT_MIN, "std", 10)


class MinRetKurtAve(BaseFactor):
    """分钟收益峰度 — 通联 H2L 复现 (ok): RKURT 的20 日均值; 对通联真值 |截面秩相关| 0.965; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_RET_KURT_AVE"
    factor_name = "分钟收益峰度"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): RKURT 的20 日均值; 对通联真值 |截面秩相关| 0.965; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RKURT, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RKURT, "mean", 10)


class MinRetSkewAve(BaseFactor):
    """分钟收益偏度 — 通联 H2L 复现 (partial): RSKEW 的20 日均值; 对通联真值 |截面秩相关| 0.848; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_RET_SKEW_AVE"
    factor_name = "分钟收益偏度"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): RSKEW 的20 日均值; 对通联真值 |截面秩相关| 0.848; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RSKEW, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RSKEW, "mean", 10)


class MinRetSkewStd(BaseFactor):
    """分钟收益偏度稳定性 — 通联 H2L 复现 (partial): ISKEW_MIN 的20 日样本标准差; 对通联真值 |截面秩相关| 0.892; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_RET_SKEW_STD"
    factor_name = "分钟收益偏度稳定性"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): ISKEW_MIN 的20 日样本标准差; 对通联真值 |截面秩相关| 0.892; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_ISKEW_MIN, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_ISKEW_MIN, "std", 10)


class MinRetStdAve(BaseFactor):
    """分钟收益标准差 — 通联 H2L 复现 (ok): PROFIT_WAVE 的20 日均值; 对通联真值 |截面秩相关| 0.995; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_RET_STD_AVE"
    factor_name = "分钟收益标准差"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): PROFIT_WAVE 的20 日均值; 对通联真值 |截面秩相关| 0.995; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_PROFIT_WAVE, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_PROFIT_WAVE, "mean", 10)


class MinRetStdStd(BaseFactor):
    """分钟收益方差稳定性 — 通联 H2L 复现 (ok): IVOL_MIN 的20 日样本标准差; 对通联真值 |截面秩相关| 0.969; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_RET_STD_STD"
    factor_name = "分钟收益方差稳定性"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): IVOL_MIN 的20 日样本标准差; 对通联真值 |截面秩相关| 0.969; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_IVOL_MIN, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_IVOL_MIN, "std", 10)


class MinVolKurtAve(BaseFactor):
    """分钟换手率峰度 — 通联 H2L 复现 (ok): TRKURT 的20 日均值; 对通联真值 |截面秩相关| 0.987; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_VOL_KURT_AVE"
    factor_name = "分钟换手率峰度"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TRKURT 的20 日均值; 对通联真值 |截面秩相关| 0.987; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRKURT, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRKURT, "mean", 10)


class MinVolSkewAve(BaseFactor):
    """分钟换手率偏度 — 通联 H2L 复现 (partial): TRSKEW 的20 日均值; 对通联真值 |截面秩相关| 0.937; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_VOL_SKEW_AVE"
    factor_name = "分钟换手率偏度"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): TRSKEW 的20 日均值; 对通联真值 |截面秩相关| 0.937; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRSKEW, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRSKEW, "mean", 10)


class MinVolSkewStd(BaseFactor):
    """分钟换手率偏度稳定性 — 通联 H2L 复现 (partial): TRSKEW 的20 日样本标准差; 对通联真值 |截面秩相关| 0.887; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_VOL_SKEW_STD"
    factor_name = "分钟换手率偏度稳定性"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): TRSKEW 的20 日样本标准差; 对通联真值 |截面秩相关| 0.887; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRSKEW, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRSKEW, "std", 10)


class MinVolStdAve(BaseFactor):
    """分钟换手率标准差 — 通联 H2L 复现 (ok): TRVOL 的20 日均值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_VOL_STD_AVE"
    factor_name = "分钟换手率标准差"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TRVOL 的20 日均值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRVOL, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRVOL, "mean", 10)


class MinVolStdStd(BaseFactor):
    """分钟换手率方差稳定性 — 通联 H2L 复现 (ok): TRVOL 的20 日样本标准差; 对通联真值 |截面秩相关| 0.990; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MIN_VOL_STD_STD"
    factor_name = "分钟换手率方差稳定性"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TRVOL 的20 日样本标准差; 对通联真值 |截面秩相关| 0.990; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TRVOL, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TRVOL, "std", 10)


class MomL(BaseFactor):
    """大单驱动涨幅 — 通联 H2L 复现 (partial): MOM_L 的20 日均值; 对通联真值 |截面秩相关| 0.946; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MOM_L"
    factor_name = "大单驱动涨幅"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): MOM_L 的20 日均值; 对通联真值 |截面秩相关| 0.946; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_MOM_L, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_MOM_L, "mean", 10)


class Movp(BaseFactor):
    """上午&下午开盘30分钟成交量比值 — 通联 H2L 复现 (ok): VOLUME_RATIO 的20 日均值; 对通联真值 |截面秩相关| 0.974; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "MOVP"
    factor_name = "上午&下午开盘30分钟成交量比值"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): VOLUME_RATIO 的20 日均值; 对通联真值 |截面秩相关| 0.974; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VOLUME_RATIO, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VOLUME_RATIO, "mean", 10)


class Ncv(BaseFactor):
    """一致卖出成交占比 — 通联 H2L 复现 (ok): NCV_GE 的20 日均值; 对通联真值 |截面秩相关| 0.996; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "NCV"
    factor_name = "一致卖出成交占比"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): NCV_GE 的20 日均值; 对通联真值 |截面秩相关| 0.996; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_NCV_GE, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_NCV_GE, "mean", 10)


class NetInflowLRatio(BaseFactor):
    """大单资金净流入率 — 通联 H2L 复现 (partial): NET_INFLOW_L_RATIO 的20 日均值; 对通联真值 |截面秩相关| 0.935; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "NET_INFLOW_L_RATIO"
    factor_name = "大单资金净流入率"
    author = "panyue"
    version = "0.4.0"
    category = "sentiment"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): NET_INFLOW_L_RATIO 的20 日均值; 对通联真值 |截面秩相关| 0.935; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_NET_INFLOW_L_RATIO, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_NET_INFLOW_L_RATIO, "mean", 10)


class Ocvp(BaseFactor):
    """集合竞价成交量占比 — 通联 H2L 复现 (partial): OCVP 的20 日均值; 对通联真值 |截面秩相关| 0.936; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "OCVP"
    factor_name = "集合竞价成交量占比"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): OCVP 的20 日均值; 对通联真值 |截面秩相关| 0.936; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OCVP, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OCVP, "mean", 10)


class OcBcvp(BaseFactor):
    """日内交易首尾成交量占比 — 通联 H2L 复现 (partial): OBCVP_ORI 的20 日均值; 对通联真值 |截面秩相关| 0.916; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "OC_BCVP"
    factor_name = "日内交易首尾成交量占比"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): OBCVP_ORI 的20 日均值; 对通联真值 |截面秩相关| 0.916; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OBCVP_ORI, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OBCVP_ORI, "mean", 10)


class Ovp(BaseFactor):
    """隔夜与午盘收益差 — 通联 H2L 复现 (partial): OVP 的20 日均值; 对通联真值 |截面秩相关| 0.949; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "OVP"
    factor_name = "隔夜与午盘收益差"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): OVP 的20 日均值; 对通联真值 |截面秩相关| 0.949; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_OVP, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_OVP, "mean", 10)


class Pcv(BaseFactor):
    """一致买入成交占比 — 通联 H2L 复现 (ok): PCV_GE 的20 日均值; 对通联真值 |截面秩相关| 0.996; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "PCV"
    factor_name = "一致买入成交占比"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): PCV_GE 的20 日均值; 对通联真值 |截面秩相关| 0.996; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_PCV_GE, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_PCV_GE, "mean", 10)


class PvCorr(BaseFactor):
    """日内价格与成交量的相关性 — 通联 H2L 复现 (ok): INTRADAY_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "PV_CORR"
    factor_name = "日内价格与成交量的相关性"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): INTRADAY_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.993; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_CORR, "mean", 10)


class RetOv(BaseFactor):
    """隔夜收益率 — 通联 H2L 复现 (partial): INTRADAY_MOMENTUM_0H 的20 日均值; 对通联真值 |截面秩相关| 0.899; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "RET_OV"
    factor_name = "隔夜收益率"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): INTRADAY_MOMENTUM_0H 的20 日均值; 对通联真值 |截面秩相关| 0.899; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_INTRADAY_MOMENTUM_0H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_INTRADAY_MOMENTUM_0H, "mean", 10)


class RetVolC(BaseFactor):
    """成交量高频切割反转 — 通联 H2L 复现 (ok): D_RVOLC 的20 日均值; 对通联真值 |截面秩相关| 0.980; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "RET_VOL_C"
    factor_name = "成交量高频切割反转"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): D_RVOLC 的20 日均值; 对通联真值 |截面秩相关| 0.980; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_RVOLC, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_RVOLC, "mean", 10)


class RetVolW(BaseFactor):
    """成交量加权反转 — 通联 H2L 复现 (partial): REVERSE_VOLUME 的20 日均值; 对通联真值 |截面秩相关| 0.941; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "RET_VOL_W"
    factor_name = "成交量加权反转"
    author = "panyue"
    version = "0.4.0"
    category = "reversal"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): REVERSE_VOLUME 的20 日均值; 对通联真值 |截面秩相关| 0.941; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_REVERSE_VOLUME, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_REVERSE_VOLUME, "mean", 10)


class RvCorr(BaseFactor):
    """涨跌幅与成交量的相关性 — 通联 H2L 复现 (ok): RV_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.965; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "RV_CORR"
    factor_name = "涨跌幅与成交量的相关性"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): RV_CORR 的20 日均值; 对通联真值 |截面秩相关| 0.965; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RV_CORR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RV_CORR, "mean", 10)


class Tr0h(BaseFactor):
    """隔夜流通换手率 — 通联 H2L 复现 (ok): TR_0H 的20 日均值; 对通联真值 |截面秩相关| 0.987; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "TR_0H"
    factor_name = "隔夜流通换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TR_0H 的20 日均值; 对通联真值 |截面秩相关| 0.987; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_0H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_0H, "mean", 10)


class Tr1h(BaseFactor):
    """第1小时流通换手率 — 通联 H2L 复现 (ok): TR_1H 的20 日均值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "TR_1H"
    factor_name = "第1小时流通换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TR_1H 的20 日均值; 对通联真值 |截面秩相关| 0.999; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_1H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_1H, "mean", 10)


class Tr2h(BaseFactor):
    """第2小时流通换手率 — 通联 H2L 复现 (ok): TR_2H 的20 日均值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "TR_2H"
    factor_name = "第2小时流通换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TR_2H 的20 日均值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_2H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_2H, "mean", 10)


class Tr3h(BaseFactor):
    """第3小时流通换手率 — 通联 H2L 复现 (ok): TR_3H 的20 日均值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "TR_3H"
    factor_name = "第3小时流通换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TR_3H 的20 日均值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_3H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_3H, "mean", 10)


class Tr4h(BaseFactor):
    """第4小时流通换手率 — 通联 H2L 复现 (ok): TR_4H 的20 日均值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "TR_4H"
    factor_name = "第4小时流通换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TR_4H 的20 日均值; 对通联真值 |截面秩相关| 0.998; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_4H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_TR_4H, "mean", 10)


class TrPure0h(BaseFactor):
    """隔夜纯净换手率 — 通联 H2L 复现 (partial): TR_0H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.941; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "TR_PURE_0H"
    factor_name = "隔夜纯净换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): TR_0H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.941; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_0H, window=20), Dependency(MX_TR_1H, window=20), Dependency(MX_TR_2H, window=20), Dependency(MX_TR_3H, window=20), Dependency(MX_TR_4H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _cslogres(data, MX_TR_0H, (MX_TR_0H, MX_TR_1H, MX_TR_2H, MX_TR_3H, MX_TR_4H,), 10)


class TrPure1h(BaseFactor):
    """第1小时纯净换手率 — 通联 H2L 复现 (ok): TR_1H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.969; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "TR_PURE_1H"
    factor_name = "第1小时纯净换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TR_1H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.969; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_1H, window=20), Dependency(MX_TR_0H, window=20), Dependency(MX_TR_2H, window=20), Dependency(MX_TR_3H, window=20), Dependency(MX_TR_4H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _cslogres(data, MX_TR_1H, (MX_TR_0H, MX_TR_1H, MX_TR_2H, MX_TR_3H, MX_TR_4H,), 10)


class TrPure2h(BaseFactor):
    """第2小时纯净换手率 — 通联 H2L 复现 (ok): TR_2H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.984; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "TR_PURE_2H"
    factor_name = "第2小时纯净换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TR_2H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.984; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_2H, window=20), Dependency(MX_TR_0H, window=20), Dependency(MX_TR_1H, window=20), Dependency(MX_TR_3H, window=20), Dependency(MX_TR_4H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _cslogres(data, MX_TR_2H, (MX_TR_0H, MX_TR_1H, MX_TR_2H, MX_TR_3H, MX_TR_4H,), 10)


class TrPure3h(BaseFactor):
    """第3小时纯净换手率 — 通联 H2L 复现 (ok): TR_3H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.994; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "TR_PURE_3H"
    factor_name = "第3小时纯净换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TR_3H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.994; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_3H, window=20), Dependency(MX_TR_0H, window=20), Dependency(MX_TR_1H, window=20), Dependency(MX_TR_2H, window=20), Dependency(MX_TR_4H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _cslogres(data, MX_TR_3H, (MX_TR_0H, MX_TR_1H, MX_TR_2H, MX_TR_3H, MX_TR_4H,), 10)


class TrPure4h(BaseFactor):
    """第4小时纯净换手率 — 通联 H2L 复现 (partial): TR_4H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.941; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "TR_PURE_4H"
    factor_name = "第4小时纯净换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): TR_4H 的20 日均值后对参与列之和做截面对数回归的残差; 对通联真值 |截面秩相关| 0.941; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_4H, window=20), Dependency(MX_TR_0H, window=20), Dependency(MX_TR_1H, window=20), Dependency(MX_TR_2H, window=20), Dependency(MX_TR_3H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _cslogres(data, MX_TR_4H, (MX_TR_0H, MX_TR_1H, MX_TR_2H, MX_TR_3H, MX_TR_4H,), 10)


class TrPureReform(BaseFactor):
    """结构化纯净换手率 — 通联 H2L 复现 (ok): TR_2H 的五段 20 日纯净换手的固定加权和 [拟合值]; 对通联真值 |截面秩相关| 0.971; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "TR_PURE_REFORM"
    factor_name = "结构化纯净换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): TR_2H 的五段 20 日纯净换手的固定加权和 [拟合值]; 对通联真值 |截面秩相关| 0.971; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_TR_2H, window=20), Dependency(MX_TR_0H, window=20), Dependency(MX_TR_1H, window=20), Dependency(MX_TR_3H, window=20), Dependency(MX_TR_4H, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _cslogres_reform(data, MX_TR_2H, (MX_TR_0H, MX_TR_1H, MX_TR_2H, MX_TR_3H, MX_TR_4H,), 10)


class Upp(BaseFactor):
    """分钟加权上行波动率 — 通联 H2L 复现 (ok): D_UPP 的20 日均值; 对通联真值 |截面秩相关| 0.954; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "UPP"
    factor_name = "分钟加权上行波动率"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): D_UPP 的20 日均值; 对通联真值 |截面秩相关| 0.954; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_UPP, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_UPP, "mean", 10)


class UpVolRatio(BaseFactor):
    """分钟上行波动占比 — 通联 H2L 复现 (partial): RSJ_RATIO 的20 日均值; 对通联真值 |截面秩相关| 0.924; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "UP_VOL_RATIO"
    factor_name = "分钟上行波动占比"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): RSJ_RATIO 的20 日均值; 对通联真值 |截面秩相关| 0.924; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_RSJ_RATIO, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_RSJ_RATIO, "mean", 10)


class VarRatio(BaseFactor):
    """不同期限成交量方差比 — 通联 H2L 复现 (partial): D_VR30 的20 日均值; 对通联真值 |截面秩相关| 0.929; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "VAR_RATIO"
    factor_name = "不同期限成交量方差比"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): D_VR30 的20 日均值; 对通联真值 |截面秩相关| 0.929; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_VR30, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_VR30, "mean", 10)


class Voll(BaseFactor):
    """大成交量下波动率 — 通联 H2L 复现 (partial): D_VOLL 的20 日均值; 对通联真值 |截面秩相关| 0.945; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "VOLL"
    factor_name = "大成交量下波动率"
    author = "panyue"
    version = "0.4.0"
    category = "volatility"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): D_VOLL 的20 日均值; 对通联真值 |截面秩相关| 0.945; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_VOLL, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_VOLL, "mean", 10)


class VpcStd(BaseFactor):
    """成交量波峰计数稳定性 — 通联 H2L 复现 (partial): VOLUME_PEAK_COUNT 的20 日样本标准差; 对通联真值 |截面秩相关| 0.900; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "VPC_STD"
    factor_name = "成交量波峰计数稳定性"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): VOLUME_PEAK_COUNT 的20 日样本标准差; 对通联真值 |截面秩相关| 0.900; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VOLUME_PEAK_COUNT, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VOLUME_PEAK_COUNT, "std", 10)


class Vwce(BaseFactor):
    """单位成交额熵 — 通联 H2L 复现 (ok): VWTE 的20 日均值; 对通联真值 |截面秩相关| 0.992; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "VWCE"
    factor_name = "单位成交额熵"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): VWTE 的20 日均值; 对通联真值 |截面秩相关| 0.992; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VWTE, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VWTE, "mean", 10)


class Vwcr(BaseFactor):
    """加权收盘价比 — 通联 H2L 复现 (ok): VWCR 的20 日均值; 对通联真值 |截面秩相关| 0.994; 方向: 反向 (越低越好) [按本地 IC 符号]"""

    factor_code = "VWCR"
    factor_name = "加权收盘价比"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): VWCR 的20 日均值; 对通联真值 |截面秩相关| 0.994; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_VWCR, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_VWCR, "mean", 10)

