"""
Factor: XYHF10_BAYES_HIGHVOL_ONSET (主) + 10 个同报告因子 + 3 个秩相关对照 + 10 个 L2 自研扩展 (SPEC §10) + 14 个合成对照 (§10.5, 含权重对照)
SPEC: factor/panyue/xy_hf10_anomaly_dispersion/SPEC.md (v0.3.0)

Artifact commands: None by default (非模型类因子, 无 handle_artifacts)

复现对象: 兴业证券《高频研究系列十 —— 成交异常、分歧状态与成交分歧结合中的 Alpha》(2026-10-21)。

分工 (SPEC 架构依据):
  matrix 层 ``matrix/derived/xyhf10_minute_anomaly.py`` 从米筐 1 分钟线逐股逐日算出 11 个单日原始值
  (分位数回归残差 / CSAD 分组回归 / 分钟级稀疏回归分歧 / 分歧命中 + 经验贝叶斯), 落成
  ``xyhf10_cn_eq_stock_anomaly_1d_<字段>``。本文件每个类只做一件事: 对自己的单日原始值取 10 日均值
  (SPEC §4.1.6: 窗口内有效天 ≥ 5 才输出; 原文「本报告所有因子均做 10 日平滑」)。

★ 相关系数口径 (SPEC 0.3.0 §4.4⑩, 用户 2026-11-19 裁定): 三个日内相关类因子主口径为线性相关;
  秩相关版作对照 (``*Spearman`` 三个类, matrix 名后缀 ``_spearman``)。
★ 首分钟收益 (SPEC 0.3.0 §4.4①): 含隔夜跳空 (C₁/昨收−1) 为 r2 主假设, 由 matrix 层处理, 本文件不涉及。

★ 方向 (SPEC §4.5): 因子值按原始定义输出, 不取负号; 负向因子在回测层 direction="low"。
  原文表格是「方向调整为正向」后的数值, 负向因子与原文对账时比 |IC|。

前视: 只读 data 切片 (execute_factor 已切到 T 及之前 10 个交易日); 无 shift(-k) / bfill / merge。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency

SMOOTH_DAYS = 10            # SPEC.3 smooth_days
SMOOTH_MIN_PERIODS = 5      # SPEC.3 smooth_min_periods [假设]

MX_VR_QUANTILE_RESID_CORR = "xyhf10_cn_eq_stock_anomaly_1d_vr_quantile_resid_corr"
MX_VR_Q80_RET_CORR = "xyhf10_cn_eq_stock_anomaly_1d_vr_q80_ret_corr"
MX_LR_SCORE_MOR = "xyhf10_cn_eq_stock_anomaly_1d_lr_score_mor"
MX_LR_BETA2_AFT_MINUS_MOR = "xyhf10_cn_eq_stock_anomaly_1d_lr_beta2_aft_minus_mor"
MX_SR_DISPERSION_STDNUMTRADES = "xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_stdnumtrades"
MX_SR_DISPERSION_MEAN_VWAP = "xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_mean_vwap"
MX_SR_DISPERSION_VOLUME_ABSRET_CORR = "xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_volume_absret_corr"
MX_HIGHVOL_ONSET = "xyhf10_cn_eq_stock_anomaly_1d_highvol_onset"
MX_LOWVOL_ONSET = "xyhf10_cn_eq_stock_anomaly_1d_lowvol_onset"
MX_BAYES_HIGHVOL_ONSET = "xyhf10_cn_eq_stock_anomaly_1d_bayes_highvol_onset"
MX_BAYES_LOWVOL_ONSET = "xyhf10_cn_eq_stock_anomaly_1d_bayes_lowvol_onset"
MX_VR_QUANTILE_RESID_CORR_SPEARMAN = "xyhf10_cn_eq_stock_anomaly_1d_vr_quantile_resid_corr_spearman"
MX_VR_Q80_RET_CORR_SPEARMAN = "xyhf10_cn_eq_stock_anomaly_1d_vr_q80_ret_corr_spearman"
MX_SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN = "xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_volume_absret_corr_spearman"


def _smooth(data: dict, field: str) -> pd.Series:
    """最近 SMOOTH_DAYS 个交易日的单日原始值按股票求均值, 有效天不足 SMOOTH_MIN_PERIODS 置 NaN。"""
    w = data[field].astype("float64").replace([np.inf, -np.inf], np.nan)
    out = w.mean(axis=0, skipna=True)
    return out.where(w.notna().sum(axis=0) >= SMOOTH_MIN_PERIODS)


class Factor(BaseFactor):
    """贝叶斯放量分歧命中 — 放量后 5 分钟内进入分歧的后验概率, 相对非放量分钟越低越好。"""

    factor_code = "XYHF10_BAYES_HIGHVOL_ONSET"
    factor_name = "贝叶斯放量分歧命中"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "异常放量分钟之后 5 分钟内进入分歧的概率, 相对非放量分钟越低越好 (经验贝叶斯收缩, 10 日平滑); 方向: 正向 (因子值 = log 对照组 − log 事件组, 越高越好)"
    origin = "research_replication"

    dependencies = (Dependency(MX_BAYES_HIGHVOL_ONSET, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_BAYES_HIGHVOL_ONSET)


class VrQuantileResidCorr(BaseFactor):
    """上下分位残差相关 — 成交量相对自身条件分布整体平移的程度 (正向)。"""

    factor_code = "XYHF10_VR_QUANTILE_RESID_CORR"
    factor_name = "上下分位残差相关"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "条件分位数回归 20% 与 80% 残差的日内线性相关, 高 = 成交量整体平移、需求持续 (10 日平滑); 方向: 正向 (越高越好)"
    origin = "research_replication"

    dependencies = (Dependency(MX_VR_QUANTILE_RESID_CORR, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_VR_QUANTILE_RESID_CORR)


class VrQ80RetCorr(BaseFactor):
    """异常放量与收益相关 — 异常放量集中在上涨分钟的程度 (负向)。"""

    factor_code = "XYHF10_VR_Q80_RET_CORR"
    factor_name = "异常放量与收益相关"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "80% 分位成交残差与有符号分钟收益的日内线性相关, 高 = 追涨放量透支买力 (负向, 10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_VR_Q80_RET_CORR, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_VR_Q80_RET_CORR)


class LrScoreMor(BaseFactor):
    """早盘相对市场偏离拟合优度 — 早盘偏离被市场共同波动解释的比例 (负向)。"""

    factor_code = "XYHF10_LR_SCORE_MOR"
    factor_name = "早盘相对市场偏离拟合优度"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "10:00 前 CSAD 对市场一次项与平方项回归的 R², 高 = 个股信息含量低 (负向, 10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_LR_SCORE_MOR, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_LR_SCORE_MOR)


class LrBeta2AftMinusMor(BaseFactor):
    """午后减早盘非线性响应 — 从共性主导转向个股信息主导的程度 (正向)。"""

    factor_code = "XYHF10_LR_BETA2_AFT_MINUS_MOR"
    factor_name = "午后减早盘非线性响应"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "10:00 后减 10:00 前的 CSAD 二次项系数, 高 = 盘中个股信息持续释放 (正向, 10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_LR_BETA2_AFT_MINUS_MOR, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_LR_BETA2_AFT_MINUS_MOR)


class SrDispersionStdNumTrades(BaseFactor):
    """分歧分钟成交笔数离散度 — 分歧时成交是否集中爆发 (负向; 2021-06-25 起才有数据)。"""

    factor_code = "XYHF10_SR_DISPERSION_STDNUMTRADES"
    factor_name = "分歧分钟成交笔数离散度"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "分歧分钟成交笔数标准差 / 全天平均成交笔数, 高 = 瞬时投机爆发 (负向, 10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_SR_DISPERSION_STDNUMTRADES, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_SR_DISPERSION_STDNUMTRADES)


class SrDispersionMeanVwap(BaseFactor):
    """分歧分钟相对均价 — 分歧发生在日内价格区间的相对位置 (负向)。"""

    factor_code = "XYHF10_SR_DISPERSION_MEAN_VWAP"
    factor_name = "分歧分钟相对均价"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "分歧分钟平均 VWAP / 全天平均 VWAP, 高 = 分歧集中在日内高价区 (负向, 10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_SR_DISPERSION_MEAN_VWAP, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_SR_DISPERSION_MEAN_VWAP)


class SrDispersionVolumeAbsretCorr(BaseFactor):
    """分歧分钟量与波动相关 — 分歧时放量是否伴随大幅波动 (负向)。"""

    factor_code = "XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR"
    factor_name = "分歧分钟量与波动相关"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "分歧分钟内成交量与绝对收益的线性相关, 高 = 深度差冲击成本高 (负向, 10 日平滑); 方向: 负向 (越低越好)"
    origin = "research_replication"

    dependencies = (Dependency(MX_SR_DISPERSION_VOLUME_ABSRET_CORR, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_SR_DISPERSION_VOLUME_ABSRET_CORR)


class HighVolOnset(BaseFactor):
    """放量分歧命中 — 放量后不易激活分歧 = 冲击吸收能力强 (正向, 伪计数版)。"""

    factor_code = "XYHF10_HIGHVOL_ONSET"
    factor_name = "放量分歧命中"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非放量与放量分钟后 5 分钟分歧命中率的对数比 (伪计数 0.5/1), 高 = 放量冲击被吸收 (10 日平滑); 方向: 正向 (越高越好)"
    origin = "research_replication"

    dependencies = (Dependency(MX_HIGHVOL_ONSET, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_HIGHVOL_ONSET)


class LowVolOnset(BaseFactor):
    """缩量分歧命中 — 缩量后容易激活分歧 = 流动性脆弱、风险补偿高 (负向, 伪计数版)。"""

    factor_code = "XYHF10_LOWVOL_ONSET"
    factor_name = "缩量分歧命中"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非缩量与缩量分钟后 5 分钟分歧命中率的对数比 (伪计数 0.5/1), 负向 (10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_LOWVOL_ONSET, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_LOWVOL_ONSET)


class BayesLowVolOnset(BaseFactor):
    """贝叶斯缩量分歧命中 — 缩量镜像的经验贝叶斯版 (负向 [假设, 镜像缩量基础版])。"""

    factor_code = "XYHF10_BAYES_LOWVOL_ONSET"
    factor_name = "贝叶斯缩量分歧命中"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非缩量与缩量分钟后 5 分钟分歧后验命中率的对数比 (当日截面 Beta 先验收缩), 负向 (10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_BAYES_LOWVOL_ONSET, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_BAYES_LOWVOL_ONSET)


# ── 对照: 日内秩相关版 (SPEC §4.4⑩, 与主口径同轮回测) ─────────────────

class VrQuantileResidCorrSpearman(BaseFactor):
    """上下分位残差相关 — 秩相关对照版。"""

    factor_code = "XYHF10_VR_QUANTILE_RESID_CORR_SPEARMAN"
    factor_name = "上下分位残差相关 (秩相关对照)"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "条件分位数回归 20% 与 80% 残差的日内秩相关 (主口径为线性相关, 本类为对照, 10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_VR_QUANTILE_RESID_CORR_SPEARMAN, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_VR_QUANTILE_RESID_CORR_SPEARMAN)


class VrQ80RetCorrSpearman(BaseFactor):
    """异常放量与收益相关 — 秩相关对照版 (负向)。"""

    factor_code = "XYHF10_VR_Q80_RET_CORR_SPEARMAN"
    factor_name = "异常放量与收益相关 (秩相关对照)"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "80% 分位成交残差与有符号分钟收益的日内秩相关 (对照, 负向, 10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_VR_Q80_RET_CORR_SPEARMAN, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_VR_Q80_RET_CORR_SPEARMAN)


class SrDispersionVolumeAbsretCorrSpearman(BaseFactor):
    """分歧分钟量与波动相关 — 秩相关对照版 (负向)。"""

    factor_code = "XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN"
    factor_name = "分歧分钟量与波动相关 (秩相关对照)"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "分歧分钟内成交量与绝对收益的秩相关 (对照, 负向, 10 日平滑)"
    origin = "research_replication"

    dependencies = (Dependency(MX_SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN)


# ------------------------------------------------------------------------------------------------
# SPEC §10 迭代扩展: L2 分钟维度 (自研, origin = self_built, 不对账原文; 方向不预设, 一律 direction=high 回测)
# 单日原始值由 matrix/derived/xyhf10_l2_anomaly.py 从第一层分钟流量表 + 日级缓存 v3 逐分钟状态算出;
# 本段每个类同样只做 10 日平滑。
# ------------------------------------------------------------------------------------------------

MX_L2_TAKERBUY_ONSET = "xyhf10_cn_eq_stock_l2anomaly_1d_takerbuy_onset"
MX_L2_TAKERSELL_ONSET = "xyhf10_cn_eq_stock_l2anomaly_1d_takersell_onset"
MX_L2_NEWORDER_ONSET = "xyhf10_cn_eq_stock_l2anomaly_1d_neworder_onset"
MX_L2_CANCEL_ONSET = "xyhf10_cn_eq_stock_l2anomaly_1d_cancel_onset"
MX_L2_HIGHVOL_BUY_MINUS_SELL_ONSET = "xyhf10_cn_eq_stock_l2anomaly_1d_highvol_buy_minus_sell_onset"
MX_L2_DISP_TAKER_IMBALANCE = "xyhf10_cn_eq_stock_l2anomaly_1d_disp_taker_imbalance"
MX_L2_DISP_CANCEL_RATIO = "xyhf10_cn_eq_stock_l2anomaly_1d_disp_cancel_ratio"
MX_L2_DISP_FASTCANCEL_SHARE = "xyhf10_cn_eq_stock_l2anomaly_1d_disp_fastcancel_share"
MX_L2_CANCEL_QUANTILE_RESID_CORR = "xyhf10_cn_eq_stock_l2anomaly_1d_cancel_quantile_resid_corr"
MX_L2_NEWORDER_QUANTILE_RESID_CORR = "xyhf10_cn_eq_stock_l2anomaly_1d_neworder_quantile_resid_corr"


class L2TakerBuyOnset(BaseFactor):
    """L1 主动买异常后分歧概率 — 主动买入量异常放大的分钟之后 5 分钟内进入分歧的概率, 相对其余分钟。"""

    factor_code = "XYHF10_L2_TAKERBUY_ONSET"
    factor_name = "主动买异常后分歧概率"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "主动买入成交量异常放大的分钟之后 5 分钟内进入分歧的概率 (对数, 对照组减事件组; 经验贝叶斯收缩, 10 日平滑)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_TAKERBUY_ONSET, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_TAKERBUY_ONSET)


class L2TakerSellOnset(BaseFactor):
    """L2 主动卖异常后分歧概率。"""

    factor_code = "XYHF10_L2_TAKERSELL_ONSET"
    factor_name = "主动卖异常后分歧概率"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "主动卖出成交量异常放大的分钟之后 5 分钟内进入分歧的概率 (对数, 对照组减事件组; 经验贝叶斯收缩, 10 日平滑)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_TAKERSELL_ONSET, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_TAKERSELL_ONSET)


class L2NewOrderOnset(BaseFactor):
    """L3 新增委托异常后分歧概率。"""

    factor_code = "XYHF10_L2_NEWORDER_ONSET"
    factor_name = "新增委托异常后分歧概率"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "新增委托量异常放大的分钟之后 5 分钟内进入分歧的概率 (对数, 对照组减事件组; 经验贝叶斯收缩, 10 日平滑)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_NEWORDER_ONSET, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_NEWORDER_ONSET)


class L2CancelOnset(BaseFactor):
    """L4 撤单异常后分歧概率。"""

    factor_code = "XYHF10_L2_CANCEL_ONSET"
    factor_name = "撤单异常后分歧概率"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "撤单量异常放大的分钟之后 5 分钟内进入分歧的概率 (对数, 对照组减事件组; 经验贝叶斯收缩, 10 日平滑)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_CANCEL_ONSET, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_CANCEL_ONSET)


class L2HighVolBuyMinusSellOnset(BaseFactor):
    """L5 放量按主动方向拆分 — 主动买占优的放量分钟与主动卖占优的放量分钟, 之后进入分歧的概率之差。"""

    factor_code = "XYHF10_L2_HIGHVOL_BUY_MINUS_SELL_ONSET"
    factor_name = "放量按主动方向拆分"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "原文放量分钟按主动买 / 主动卖占优拆两组, 之后 5 分钟进入分歧的概率对数差 (买组减卖组; 10 日平滑)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_HIGHVOL_BUY_MINUS_SELL_ONSET, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_HIGHVOL_BUY_MINUS_SELL_ONSET)


class L2DispTakerImbalance(BaseFactor):
    """L6 分歧分钟主动买卖失衡 — 分歧分钟内的主动买卖失衡, 减去全天的主动买卖失衡。"""

    factor_code = "XYHF10_L2_DISP_TAKER_IMBALANCE"
    factor_name = "分歧分钟主动买卖失衡"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "分歧分钟的 (主动买−主动卖)/(主动买+主动卖) 减全天同一比值 (10 日平滑)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_DISP_TAKER_IMBALANCE, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_DISP_TAKER_IMBALANCE)


class L2DispCancelRatio(BaseFactor):
    """L7 分歧分钟撤单相对委托 — 分歧分钟的撤单 / 新增委托, 相对全天同一比值 (对数)。"""

    factor_code = "XYHF10_L2_DISP_CANCEL_RATIO"
    factor_name = "分歧分钟撤单相对委托"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "ln[(分歧分钟撤单量/新增委托量) ÷ (全天撤单量/新增委托量)] (10 日平滑)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_DISP_CANCEL_RATIO, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_DISP_CANCEL_RATIO)


class L2DispFastCancelShare(BaseFactor):
    """L8 分歧分钟快撤占比 — 分歧分钟撤单中 10 秒内撤的占比, 减全天同一占比。"""

    factor_code = "XYHF10_L2_DISP_FASTCANCEL_SHARE"
    factor_name = "分歧分钟快撤占比"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "分歧分钟撤单量中存活不足 10 秒的占比, 减全天同一占比 (10 日平滑); 方向: 负向 (越低越好; 2021-08~2026-10 日 IC −0.037, 逐年为负)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_DISP_FASTCANCEL_SHARE, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_DISP_FASTCANCEL_SHARE)


class L2CancelQuantileResidCorr(BaseFactor):
    """L9 撤单上下分位残差相关 — 撤单量相对自身条件分布整体平移的程度。"""

    factor_code = "XYHF10_L2_CANCEL_QUANTILE_RESID_CORR"
    factor_name = "撤单上下分位残差相关"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "相对撤单量 20% 与 80% 条件分位数回归残差的日内线性相关 (10 日平滑)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_CANCEL_QUANTILE_RESID_CORR, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_CANCEL_QUANTILE_RESID_CORR)


class L2NewOrderQuantileResidCorr(BaseFactor):
    """L10 委托上下分位残差相关 — 新增委托量相对自身条件分布整体平移的程度。"""

    factor_code = "XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR"
    factor_name = "委托上下分位残差相关"
    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "相对新增委托量 20% 与 80% 条件分位数回归残差的日内线性相关 (10 日平滑)"
    origin = "self_built"

    dependencies = (Dependency(MX_L2_NEWORDER_QUANTILE_RESID_CORR, window=SMOOTH_DAYS),)

    def calc(self, data: dict) -> pd.Series:
        return _smooth(data, MX_L2_NEWORDER_QUANTILE_RESID_CORR)


# ------------------------------------------------------------------------------------------------
# §10.5 合成对照 (用户 2026-11-19 要求, 非预登记): 成员因子值 × 方向号 → 截面百分位排名 → 等权平均。
# 逐族两层 = 同族原文先等权合成, 再与 L2 因子各占一半; 总合成 = 所有成员一层等权。缺值成员跳过, 全缺才缺; 不再平滑。
# 方向号: 原文按 §7.2.3 回测方向; L2 按 §10.4 全窗口平台 IC 符号 (初步窗口暂用 r8 符号, 全窗口跑完核对)。
# ------------------------------------------------------------------------------------------------

CMP_HV = (("XYHF10_BAYES_HIGHVOL_ONSET", 1),)
CMP_VR = (("XYHF10_VR_QUANTILE_RESID_CORR", 1),)
CMP_SR3 = (("XYHF10_SR_DISPERSION_STDNUMTRADES", -1), ("XYHF10_SR_DISPERSION_MEAN_VWAP", -1),
           ("XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR", -1))
CMP_PAPER11 = CMP_HV + CMP_VR + CMP_SR3 + (
    ("XYHF10_VR_Q80_RET_CORR", -1), ("XYHF10_LR_SCORE_MOR", -1), ("XYHF10_LR_BETA2_AFT_MINUS_MOR", 1),
    ("XYHF10_HIGHVOL_ONSET", 1), ("XYHF10_LOWVOL_ONSET", -1), ("XYHF10_BAYES_LOWVOL_ONSET", -1))
CMP_L2_SIGN = {
    "XYHF10_L2_TAKERBUY_ONSET": 1, "XYHF10_L2_TAKERSELL_ONSET": 1, "XYHF10_L2_NEWORDER_ONSET": 1,
    "XYHF10_L2_CANCEL_ONSET": 1, "XYHF10_L2_HIGHVOL_BUY_MINUS_SELL_ONSET": -1,
    "XYHF10_L2_DISP_TAKER_IMBALANCE": -1, "XYHF10_L2_DISP_CANCEL_RATIO": -1, "XYHF10_L2_DISP_FASTCANCEL_SHARE": -1,
    "XYHF10_L2_CANCEL_QUANTILE_RESID_CORR": 1, "XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR": 1,
}


def _l2(code: str) -> tuple:
    return ((code, CMP_L2_SIGN[code]),)


def _deps(*groups: tuple) -> tuple:
    return tuple(Dependency(c, window=1) for c in dict.fromkeys(c for g in groups for c, _ in g))


def _rank_mean(data: dict, group: tuple) -> pd.Series:
    """组内各成员 (值 × 方向号) 的截面百分位排名, 按股票对有值成员求平均。"""
    ranks = [(data[c].iloc[-1].astype("float64").replace([np.inf, -np.inf], np.nan) * s).rank(pct=True) for c, s in group]
    return pd.concat(ranks, axis=1).mean(axis=1, skipna=True)


class _RankComposite(BaseFactor):
    """合成中间基类 (下划线开头, 不注册为因子): GROUPS 为若干组 (代码, 方向号); 先组内平均, 再组间等权平均。"""

    author = "panyue"
    version = "0.3.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    GROUPS: tuple = ()

    def calc(self, data: dict) -> pd.Series:
        return pd.concat([_rank_mean(data, g) for g in self.GROUPS], axis=1).mean(axis=1, skipna=True)


class CmpSrPaper(_RankComposite):
    """基线: 三个分歧分钟原文因子等权。"""

    factor_code = "XYHF10_CMP_SR_PAPER"
    factor_name = "合成·分歧分钟三因子 (基线)"
    description = "成交笔数离散度 / 相对均价 / 量与波动相关 (均取负向) 截面排名等权"
    origin = "matrix_derived"
    GROUPS = (CMP_SR3,)
    dependencies = _deps(*GROUPS)


class CmpHvTakerBuy(_RankComposite):
    factor_code = "XYHF10_CMP_HV_TAKERBUY"
    factor_name = "合成·贝叶斯放量 + 主动买异常"
    description = "贝叶斯放量分歧命中与主动买异常后分歧概率各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_HV, _l2("XYHF10_L2_TAKERBUY_ONSET"))
    dependencies = _deps(*GROUPS)


class CmpHvTakerSell(_RankComposite):
    factor_code = "XYHF10_CMP_HV_TAKERSELL"
    factor_name = "合成·贝叶斯放量 + 主动卖异常"
    description = "贝叶斯放量分歧命中与主动卖异常后分歧概率各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_HV, _l2("XYHF10_L2_TAKERSELL_ONSET"))
    dependencies = _deps(*GROUPS)


class CmpHvNewOrder(_RankComposite):
    factor_code = "XYHF10_CMP_HV_NEWORDER"
    factor_name = "合成·贝叶斯放量 + 新增委托异常"
    description = "贝叶斯放量分歧命中与新增委托异常后分歧概率各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_HV, _l2("XYHF10_L2_NEWORDER_ONSET"))
    dependencies = _deps(*GROUPS)


class CmpHvCancel(_RankComposite):
    factor_code = "XYHF10_CMP_HV_CANCEL"
    factor_name = "合成·贝叶斯放量 + 撤单异常"
    description = "贝叶斯放量分歧命中与撤单异常后分歧概率各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_HV, _l2("XYHF10_L2_CANCEL_ONSET"))
    dependencies = _deps(*GROUPS)


class CmpHvHighVolBuyMinusSell(_RankComposite):
    factor_code = "XYHF10_CMP_HV_HIGHVOL_BUY_MINUS_SELL"
    factor_name = "合成·贝叶斯放量 + 放量方向拆分"
    description = "贝叶斯放量分歧命中与放量按主动方向拆分 (负向) 各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_HV, _l2("XYHF10_L2_HIGHVOL_BUY_MINUS_SELL_ONSET"))
    dependencies = _deps(*GROUPS)


class CmpSrDispTakerImbalance(_RankComposite):
    factor_code = "XYHF10_CMP_SR_DISP_TAKER_IMBALANCE"
    factor_name = "合成·分歧分钟三因子 + 主动买卖失衡"
    description = "分歧分钟三因子等权合成与分歧分钟主动买卖失衡 (负向) 各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_SR3, _l2("XYHF10_L2_DISP_TAKER_IMBALANCE"))
    dependencies = _deps(*GROUPS)


class CmpSrDispCancelRatio(_RankComposite):
    factor_code = "XYHF10_CMP_SR_DISP_CANCEL_RATIO"
    factor_name = "合成·分歧分钟三因子 + 撤单相对委托"
    description = "分歧分钟三因子等权合成与分歧分钟撤单相对委托 (负向) 各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_SR3, _l2("XYHF10_L2_DISP_CANCEL_RATIO"))
    dependencies = _deps(*GROUPS)


class CmpSrDispFastCancelShare(_RankComposite):
    factor_code = "XYHF10_CMP_SR_DISP_FASTCANCEL_SHARE"
    factor_name = "合成·分歧分钟三因子 + 快撤占比"
    description = "分歧分钟三因子等权合成与分歧分钟快撤占比 (负向) 各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_SR3, _l2("XYHF10_L2_DISP_FASTCANCEL_SHARE"))
    dependencies = _deps(*GROUPS)


class CmpVrCancelQrc(_RankComposite):
    factor_code = "XYHF10_CMP_VR_CANCEL_QRC"
    factor_name = "合成·上下分位残差相关 + 撤单版"
    description = "成交量上下分位残差相关与撤单上下分位残差相关各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_VR, _l2("XYHF10_L2_CANCEL_QUANTILE_RESID_CORR"))
    dependencies = _deps(*GROUPS)


class CmpVrNewOrderQrc(_RankComposite):
    factor_code = "XYHF10_CMP_VR_NEWORDER_QRC"
    factor_name = "合成·上下分位残差相关 + 委托版"
    description = "成交量上下分位残差相关与委托上下分位残差相关各占一半 (截面排名)"
    origin = "matrix_derived"
    GROUPS = (CMP_VR, _l2("XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR"))
    dependencies = _deps(*GROUPS)


class CmpAllPaper(_RankComposite):
    """总合成基线: 原文 11 个等权。"""

    factor_code = "XYHF10_CMP_ALL_PAPER"
    factor_name = "合成·原文 11 因子 (基线)"
    description = "原文 11 个因子按回测方向取截面排名后等权"
    origin = "matrix_derived"
    GROUPS = (CMP_PAPER11,)
    dependencies = _deps(*GROUPS)


class CmpAllPaperL2(_RankComposite):
    """总合成: 原文 11 个 + L2 10 个共 21 个等权。"""

    factor_code = "XYHF10_CMP_ALL_PAPER_L2"
    factor_name = "合成·原文 11 因子 + L2 10 因子"
    description = "原文 11 个与 L2 10 个因子按方向取截面排名后 21 个等权"
    origin = "matrix_derived"
    GROUPS = (CMP_PAPER11 + tuple(CMP_L2_SIGN.items()),)
    dependencies = _deps(*GROUPS)


# 权重对照 (§10.5, 用户 2026-11-19 追加): 总合成的每个 L2 席位换成同族原文因子 → 只剩族权重变化, 没有 L2 信息
CMP_REWEIGHT21 = CMP_PAPER11 + CMP_HV * 5 + CMP_SR3 + CMP_VR * 2


class CmpAllPaperReweight(_RankComposite):
    """权重对照: 21 席全为原文因子, 族权重与总合成相同 (贝叶斯放量 6 席 / 上下分位残差相关 3 席 / 分歧分钟三因子各 2 席 / 其余各 1 席)。"""

    factor_code = "XYHF10_CMP_ALL_PAPER_REWEIGHT"
    factor_name = "合成·原文因子按总合成族权重 (对照)"
    description = "总合成的 L2 席位换成同族原文因子后 21 席等权, 用于分离 L2 新信息与族权重变化"
    origin = "matrix_derived"
    GROUPS = (CMP_REWEIGHT21,)
    dependencies = _deps(*GROUPS)
