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

MX_AMP_VOLATILITY = "ugreen_cn_eq_stock_h2lder_1d_amp_volatility"
MX_APB_1D = "ugreen_cn_eq_stock_h2lder_1d_apb_1d"
MX_ARPP_1D = "ugreen_cn_eq_stock_h2lder_1d_arpp_1d"
MX_BCVP = "ugreen_cn_eq_stock_h2lder_1d_bcvp"
MX_BCVP15MIN = "ugreen_cn_eq_stock_h2lder_1d_bcvp15min"
MX_CLOSE_VOLUME_RATE = "ugreen_cn_eq_stock_h2lder_1d_close_volume_rate"
MX_D_AOVP5 = "ugreen_cn_eq_stock_h2lder_1d_d_aovp5"
MX_D_CORR_VPL = "ugreen_cn_eq_stock_h2lder_1d_d_corr_vpl"
MX_D_ISKEW_CO = "ugreen_cn_eq_stock_h2lder_1d_d_iskew_co"
MX_D_MTE = "ugreen_cn_eq_stock_h2lder_1d_d_mte"
MX_D_RVOLC = "ugreen_cn_eq_stock_h2lder_1d_d_rvolc"
MX_D_TRP2 = "ugreen_cn_eq_stock_h2lder_1d_d_trp2"
MX_D_UPP = "ugreen_cn_eq_stock_h2lder_1d_d_upp"
MX_D_VOLL = "ugreen_cn_eq_stock_h2lder_1d_d_voll"
MX_D_VR30 = "ugreen_cn_eq_stock_h2lder_1d_d_vr30"
MX_DP_NEG_DP_NEG_CORR = "ugreen_cn_eq_stock_h2lder_1d_dp_neg_dp_neg_corr"
MX_DP_POS_DP_POS_CORR = "ugreen_cn_eq_stock_h2lder_1d_dp_pos_dp_pos_corr"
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
MX_VWTE = "ugreen_cn_eq_stock_h2lder_1d_vwte"


def _roll(data: dict, field: str, how: str, min_periods: int = 10) -> pd.Series:
    """窗口内按股票求均值 (mean) / 样本标准差 (std, ddof=1); raw = 当日值。有效天不足 min_periods 置空。"""
    w = data[field].astype("float64").replace([np.inf, -np.inf], np.nan)
    if how == "raw":
        return w.iloc[-1]
    out = w.mean(axis=0) if how == "mean" else w.std(axis=0, ddof=1)
    return out.where(w.notna().sum(axis=0) >= min_periods)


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


class Arpp(BaseFactor):
    """基于时间尺度度量的日内买卖压 — 通联 H2L 复现 (ok): ARPP_1D 的20 日均值; 对通联真值 |截面秩相关| 0.994; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "ARPP"
    factor_name = "基于时间尺度度量的日内买卖压"
    author = "panyue"
    version = "0.4.0"
    category = "money_flow"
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
    category = "money_flow"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (ok): D_MTE 的20 日均值; 对通联真值 |截面秩相关| 0.974; 方向: 反向 (越低越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_MTE, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_MTE, "mean", 10)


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
    category = "money_flow"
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


class TrPure2h(BaseFactor):
    """第2小时纯净换手率 — 通联 H2L 复现 (partial): D_TRP2 的20 日均值; 对通联真值 |截面秩相关| 0.848; 方向: 正向 (越高越好) [按本地 IC 符号]"""

    factor_code = "TR_PURE_2H"
    factor_name = "第2小时纯净换手率"
    author = "panyue"
    version = "0.4.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "通联 H2L 复现 (partial): D_TRP2 的20 日均值; 对通联真值 |截面秩相关| 0.848; 方向: 正向 (越高越好) [按本地 IC 符号]"
    origin = "research_replication"

    dependencies = (Dependency(MX_D_TRP2, window=20),)

    def calc(self, data: dict) -> pd.Series:
        return _roll(data, MX_D_TRP2, "mean", 10)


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

