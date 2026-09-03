"""
Factor: BF_BEHAVIORAL_FINANCE (18 sub-factors)
SPEC: factor/research/panyue/bf_behavioral_finance/SPEC.md (v0.1.0)
Report: 中信建投《行为金融学在量化选股中的应用》(2023-08-27)

18 factors across 3 categories:
  - Anchoring (7): long growth 1/2/3Y, short growth QoQ/TSRank, CAF EP/BP
  - Prospect Theory (6): PTV 20/40/60M, PTV 20/40/60D
  - Herding (5): SLSV all/top10/top20/top50/top100
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor.base import BaseFactor, Dependency, Mask, PostProcess


# ── Prospect Theory parameters (Tversky & Kahneman 1992, 📖 p11) ──
PT_ALPHA = 0.88
PT_LAMBDA = 2.25
PT_GAMMA = 0.61
PT_DELTA = 0.69

# ── Shared field names (mapped to matrix via FactorRunner) ──
# ── 数据源: ricequant (行情/财务) + gogoal (一致预期) + gild (行业/基金) ──
F_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
F_ADJ = "ricequant_cn_eq_stock_quote_1d_adj_factor"
F_NP_Q = "ricequant_cn_eq_stock_fin_is_q_np_parent"  # 双 index matrix, PIT 自动处理
# Legacy derived matrices: FY1 PE/PB selection belongs in this consumer. Use
# gogoal_cn_eq_stock_consensus_by_year_con_pe/con_pb as the raw-state inputs.
F_CON_PE = "gogoal_cn_eq_stock_consensus_1d_con_pe_fy1"
F_CON_PB = "gogoal_cn_eq_stock_consensus_1d_con_pb_fy1"
F_IND_SW1 = "gild_cn_eq_stock_industry_sw1_firstindustrycode"
F_HERD_ALL_P = "gild_cn_fund_herding_all_buy_ratio"
F_HERD_ALL_N = "gild_cn_fund_herding_all_n_count"
F_HERD_T10_P = "gild_cn_fund_herding_top10_buy_ratio"
F_HERD_T10_N = "gild_cn_fund_herding_top10_n_count"
F_HERD_T20_P = "gild_cn_fund_herding_top20_buy_ratio"
F_HERD_T20_N = "gild_cn_fund_herding_top20_n_count"
F_HERD_T50_P = "gild_cn_fund_herding_top50_buy_ratio"
F_HERD_T50_N = "gild_cn_fund_herding_top50_n_count"
F_HERD_T100_P = "gild_cn_fund_herding_top100_buy_ratio"
F_HERD_T100_N = "gild_cn_fund_herding_top100_n_count"

WINSORIZE_POST = (PostProcess(name="winsorize_3sigma", method="winsorize", params={"sigma": 3.0, "mode": "drop"}),)
LOOKBACK_1Y = 252
LOOKBACK_5Y = 252 * 5 + 63

# ── WITHDRAWN 2026-06-03 ──
# 当前研究实现已撤回: 旧代码依赖的
# ricequant_cn_eq_stock_quote_1d_limit_hit 是非法 matrix。它把
# (high == low) & (volume > 0) 的业务判断隐藏在 matrix 层, 且不区分涨停/跌停一字板。
# 该 matrix 已被删除。后续修复必须直接依赖原始字段 matrix
# close/open/high/low/limit_up/limit_down/volume, 在本 factor.py 消费端显式实现交易状态逻辑。
# 在完成重写前, 本文件仅作为审计保留, 不得作为 standard gate 或生产计算依据。
#
# ── Mask: 停牌 + 涨跌停一字板 (📖 p2 §1.3 测试框架) ──
# 仅作用在价格 dep (F_CLOSE/F_ADJ), 调仓日命中规则的 (date, symbol) → NaN, 自然剔除出 universe.
# 财报/一致预期/基金持仓/行业 dep 不被 mask (与日级交易状态无关).
F_MASK_SUSPENDED = "ricequant_cn_eq_stock_quote_1d_suspended"
F_MASK_LIMIT_HIT = "ricequant_cn_eq_stock_quote_1d_limit_hit"  # INVALID/REMOVED: see WITHDRAWN note above.
COMMON_MASKS = (
    Mask(field=F_MASK_SUSPENDED, rule="eq", value=1, applies_to=(F_CLOSE, F_ADJ), name="suspended"),
    Mask(field=F_MASK_LIMIT_HIT, rule="eq", value=1, applies_to=(F_CLOSE, F_ADJ), name="limit_hit"),
)

# ── PTV helpers ──

def _v(x):
    if x >= 0:
        return x ** PT_ALPHA
    return -PT_LAMBDA * ((-x) ** PT_ALPHA)


def _wp(p):
    if p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    pg = p ** PT_GAMMA
    return pg / (pg + (1 - p) ** PT_GAMMA) ** (1 / PT_GAMMA)


def _wm(p):
    if p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    pd_ = p ** PT_DELTA
    return pd_ / (pd_ + (1 - p) ** PT_DELTA) ** (1 / PT_DELTA)


def _ptv_single(rets: np.ndarray) -> float:
    r = rets[~np.isnan(rets)]
    if len(r) < 2:
        return np.nan
    neg = np.sort(r[r < 0])
    pos = np.sort(r[r >= 0])
    m, n = len(neg), len(pos)
    N = m + n
    if N == 0:
        return np.nan
    ptv = 0.0
    for i, ri in enumerate(neg):
        rank = i + 1
        ptv += _v(ri) * (_wm(rank / N) - _wm((rank - 1) / N))
    for i, ri in enumerate(pos):
        rank_from_top = n - i
        ptv += _v(ri) * (_wp(rank_from_top / N) - _wp((rank_from_top - 1) / N))
    return ptv


# ═══════════════════════════════════════════════════════
# Anchoring — Long-term Growth (3 factors)
# ═══════════════════════════════════════════════════════

def _cum_to_single_quarter(cum_series: pd.Series) -> pd.Series:
    """累计值序列 → 单季度值序列.

    用 enddate (index) 的月份判断季度:
    - 月份 ≤ 3 → Q1 (新年度, 累计=单季, 直接取)
    - 月份 > 3 → Q2/Q3/Q4 (单季 = 当前累计 - 上期累计)
    """
    vals = cum_series.values
    dates = pd.to_datetime(cum_series.index)
    if len(vals) < 2:
        return cum_series.copy()
    single = [vals[0]]
    for i in range(1, len(vals)):
        if dates[i].month <= 3:
            single.append(vals[i])
        else:
            single.append(vals[i] - vals[i - 1])
    return pd.Series(single, index=cum_series.index)


def _extract_single_quarter_per_stock(daily_pit: pd.DataFrame) -> dict[str, pd.Series]:
    """从 PIT 日频数据提取变化点 → 拆单季度值. PIT 安全, 截面时变."""
    result = {}
    for col in daily_pit.columns:
        ts = daily_pit[col].dropna()
        if len(ts) == 0:
            continue
        changed = ts.diff().ne(0)
        changed.iloc[0] = True
        cum_pts = ts[changed]
        if len(cum_pts) < 2:
            continue
        result[col] = _cum_to_single_quarter(cum_pts)
    return result


def _calc_long_growth(data: dict, window_years: int) -> pd.Series:
    np_q_daily = data[F_NP_Q]
    quarterly_per_stock = _extract_single_quarter_per_stock(np_q_daily)

    growth_vals = {}
    n_q_per_year = 4
    n_needed = n_q_per_year * (window_years + 1)
    for stock, qs in quarterly_per_stock.items():
        if len(qs) < n_needed:
            continue
        annual_curr = qs.iloc[-n_q_per_year:].sum()
        annual_prev = qs.iloc[-(n_q_per_year * (window_years + 1)):-(n_q_per_year * window_years)].sum()
        if annual_prev == 0:
            continue
        growth_vals[stock] = (annual_curr - annual_prev) / abs(annual_prev)
    result = pd.Series(growth_vals).replace([np.inf, -np.inf], np.nan)
    return result


_GROWTH_DEPS = (
    Dependency(F_CLOSE, window=1),
    Dependency(F_NP_Q, window=LOOKBACK_5Y),
)


class Factor_AnchorLong1Y(BaseFactor):
    factor_code = "BF_ANCHOR_LONG_1Y"
    factor_name = "长期成长因子1"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "过去一年年报归母净利润同比增速"
    origin = "research_replication"
    post_processing = WINSORIZE_POST
    dependencies = _GROWTH_DEPS
    masks = COMMON_MASKS

    def calc(self, data: dict) -> pd.Series:
        return _calc_long_growth(data, 1)


class Factor_AnchorLong2Y(BaseFactor):
    factor_code = "BF_ANCHOR_LONG_2Y"
    factor_name = "长期成长因子2"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "过去两年年报归母净利润同比增速"
    origin = "research_replication"
    post_processing = WINSORIZE_POST
    dependencies = _GROWTH_DEPS
    masks = COMMON_MASKS

    def calc(self, data: dict) -> pd.Series:
        return _calc_long_growth(data, 2)


class Factor_AnchorLong3Y(BaseFactor):
    factor_code = "BF_ANCHOR_LONG_3Y"
    factor_name = "长期成长因子3"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "过去三年年报归母净利润同比增速"
    origin = "research_replication"
    post_processing = WINSORIZE_POST
    dependencies = _GROWTH_DEPS
    masks = COMMON_MASKS

    def calc(self, data: dict) -> pd.Series:
        return _calc_long_growth(data, 3)


# ═══════════════════════════════════════════════════════
# Anchoring — Short-term Growth (2 factors)
# ═══════════════════════════════════════════════════════

class Factor_AnchorShortQoQ(BaseFactor):
    factor_code = "BF_ANCHOR_SHORT_QOQ"
    factor_name = "短期成长因子1"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "单季度归母净利润同比增速"
    origin = "research_replication"
    post_processing = WINSORIZE_POST
    dependencies = _GROWTH_DEPS
    masks = COMMON_MASKS

    def calc(self, data: dict) -> pd.Series:
        quarterly_per_stock = _extract_single_quarter_per_stock(data[F_NP_Q])
        growth_vals = {}
        for stock, qs in quarterly_per_stock.items():
            if len(qs) < 5:
                continue
            curr = qs.iloc[-1]
            yago = qs.iloc[-5]
            if yago == 0:
                continue
            growth_vals[stock] = (curr - yago) / abs(yago)
        result = pd.Series(growth_vals).replace([np.inf, -np.inf], np.nan)
        return result


class Factor_AnchorShortTSRank(BaseFactor):
    factor_code = "BF_ANCHOR_SHORT_TSRANK"
    factor_name = "短期成长因子2"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "最新单季度同比增速在过去8季度的时序排名"
    origin = "research_replication"
    post_processing = WINSORIZE_POST
    dependencies = _GROWTH_DEPS
    masks = COMMON_MASKS

    def calc(self, data: dict) -> pd.Series:
        quarterly_per_stock = _extract_single_quarter_per_stock(data[F_NP_Q])
        rank_vals = {}
        for stock, qs in quarterly_per_stock.items():
            if len(qs) < 9:
                continue
            n_avail = min(8, len(qs) - 4)
            if n_avail < 2:
                continue
            growths = []
            for offset in range(n_avail):
                curr = qs.iloc[-(1 + offset)]
                yago = qs.iloc[-(5 + offset)]
                if yago == 0:
                    continue
                growths.append((curr - yago) / abs(yago))
            if len(growths) < 2:
                continue
            latest = growths[0]
            rank_vals[stock] = sum(1 for g in growths if g <= latest)
        return pd.Series(rank_vals)


# ═══════════════════════════════════════════════════════
# Anchoring — CAF (2 factors)
# ═══════════════════════════════════════════════════════

def _calc_caf(data: dict, val_field: str) -> pd.Series:
    val_df = data[val_field]
    ind_df = data[F_IND_SW1]
    if val_df.empty or ind_df.empty:
        return pd.Series(dtype=float)
    v_row = val_df.iloc[-1]
    i_row = ind_df.iloc[-1]
    fv = (1.0 / v_row).replace([np.inf, -np.inf], np.nan).dropna()
    common = fv.index.intersection(i_row.dropna().index)
    if len(common) < 20:
        return pd.Series(dtype=float)
    fv_c = fv[common]
    ind_c = i_row[common]
    ind_medians = fv_c.groupby(ind_c).median()
    result = {}
    for stock in common:
        ind = ind_c[stock]
        if ind not in ind_medians.index:
            continue
        ifv = ind_medians[ind]
        if ifv == 0 or np.isnan(ifv):
            continue
        result[stock] = (fv_c[stock] - ifv) / ifv
    return pd.Series(result)


class Factor_CAF_EP(BaseFactor):
    factor_code = "BF_ANCHOR_CAF_EP"
    factor_name = "CAF_EP"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "分析师锚定效应偏差 (EP 维度)"
    origin = "research_replication"
    post_processing = WINSORIZE_POST
    dependencies = (
        Dependency(F_CON_PE, window=1),
        Dependency(F_IND_SW1, window=1, sparse_ffill=True),
    )
    masks = COMMON_MASKS

    def calc(self, data: dict) -> pd.Series:
        return _calc_caf(data, F_CON_PE)


class Factor_CAF_BP(BaseFactor):
    factor_code = "BF_ANCHOR_CAF_BP"
    factor_name = "CAF_BP"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "分析师锚定效应偏差 (BP 维度)"
    origin = "research_replication"
    post_processing = WINSORIZE_POST
    dependencies = (
        Dependency(F_CON_PB, window=1),
        Dependency(F_IND_SW1, window=1, sparse_ffill=True),
    )
    masks = COMMON_MASKS

    def calc(self, data: dict) -> pd.Series:
        return _calc_caf(data, F_CON_PB)


# ═══════════════════════════════════════════════════════
# Prospect Theory — PTV (6 factors)
# ═══════════════════════════════════════════════════════

def _calc_ptv(data: dict, window: int, monthly: bool) -> pd.Series:
    close = data[F_CLOSE].copy()
    adj = data[F_ADJ].copy()
    close.index = pd.to_datetime(close.index)
    adj.index = pd.to_datetime(adj.index)
    adj_close = close * adj
    if monthly:
        monthly_p = adj_close.resample("ME").last()
        rets = monthly_p.pct_change().iloc[1:]
        if len(rets) < window:
            return pd.Series(dtype=float)
        rets = rets.tail(window)
    else:
        rets = adj_close.pct_change().iloc[1:]
        if len(rets) < window:
            return pd.Series(dtype=float)
        rets = rets.tail(window)
    result = {}
    for col in rets.columns:
        ptv = _ptv_single(rets[col].values)
        if not np.isnan(ptv):
            result[col] = ptv
    return pd.Series(result)


class Factor_PTV_20M(BaseFactor):
    factor_code = "BF_PROSPECT_PTV_20M"
    factor_name = "月频PTV_20M"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "20个月收益率构建累积前景理论价值 (反向)"
    dependencies = (Dependency(F_CLOSE, window=22 * 25), Dependency(F_ADJ, window=22 * 25))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_ptv(data, 20, True)


class Factor_PTV_40M(BaseFactor):
    factor_code = "BF_PROSPECT_PTV_40M"
    factor_name = "月频PTV_40M"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "40个月收益率构建累积前景理论价值 (反向)"
    dependencies = (Dependency(F_CLOSE, window=22 * 45), Dependency(F_ADJ, window=22 * 45))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_ptv(data, 40, True)


class Factor_PTV_60M(BaseFactor):
    factor_code = "BF_PROSPECT_PTV_60M"
    factor_name = "月频PTV_60M"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "60个月收益率构建累积前景理论价值 (反向)"
    dependencies = (Dependency(F_CLOSE, window=22 * 65), Dependency(F_ADJ, window=22 * 65))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_ptv(data, 60, True)


class Factor_PTV_20D(BaseFactor):
    factor_code = "BF_PROSPECT_PTV_20D"
    factor_name = "日频PTV_20D"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "20天收益率构建累积前景理论价值 (反向)"
    dependencies = (Dependency(F_CLOSE, window=30), Dependency(F_ADJ, window=30))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_ptv(data, 20, False)


class Factor_PTV_40D(BaseFactor):
    factor_code = "BF_PROSPECT_PTV_40D"
    factor_name = "日频PTV_40D"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "40天收益率构建累积前景理论价值 (反向)"
    dependencies = (Dependency(F_CLOSE, window=50), Dependency(F_ADJ, window=50))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_ptv(data, 40, False)


class Factor_PTV_60D(BaseFactor):
    factor_code = "BF_PROSPECT_PTV_60D"
    factor_name = "日频PTV_60D"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "60天收益率构建累积前景理论价值 (反向)"
    dependencies = (Dependency(F_CLOSE, window=70), Dependency(F_ADJ, window=70))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_ptv(data, 60, False)


# ═══════════════════════════════════════════════════════
# Herding — SLSV (5 factors)
# ═══════════════════════════════════════════════════════

SLSV_LOOKBACK = 1  # 仅用最新截面 (时序排名已验证无效, 保留原始 SLSV)


def _slsv_cross_section(p_row: pd.Series, n_row: pd.Series) -> pd.Series:
    """单截面 SLSV: p(i,t)/N(i,t) → LSV → SLSV. 📖p16-17"""
    from scipy.stats import binom
    common = p_row.dropna().index.intersection(n_row.dropna().index)
    if len(common) < 10:
        return pd.Series(dtype=float)
    p = p_row[common]
    n = n_row[common].astype(int).clip(lower=1)
    p_t = p.mean()
    af_vals = pd.Series(0.0, index=common)
    for s in common:
        ni = n[s]
        k = np.arange(ni + 1)
        probs = binom.pmf(k, ni, p_t)
        af_vals[s] = np.sum(probs * np.abs(k / ni - p_t))
    lsv = (p - p_t).abs() - af_vals
    return pd.Series(np.where(p > p_t, lsv, -lsv), index=common)


def _calc_slsv(data: dict, p_field: str, n_field: str) -> pd.Series:
    """SLSV 因子: 最新截面 LSV → SLSV. 📖p16-17
    原文 📖p18 "在时间序列上的排名因子" 经验证为描述因子表现而非值变换;
    时序百分位排名实测摧毁截面信号 (IC→0), 故保留原始 SLSV 截面值."""
    result = _slsv_cross_section(
        data[p_field].iloc[-1], data[n_field].iloc[-1]
    )
    return result


class Factor_SLSV_All(BaseFactor):
    factor_code = "BF_HERDING_SLSV_ALL"
    factor_name = "SLSV_all"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "全持仓 SLSV (反向)"
    dependencies = (Dependency(F_CLOSE, window=1), Dependency(F_HERD_ALL_P, window=SLSV_LOOKBACK), Dependency(F_HERD_ALL_N, window=SLSV_LOOKBACK))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_slsv(data, F_HERD_ALL_P, F_HERD_ALL_N)


class Factor_SLSV_Top10(BaseFactor):
    factor_code = "BF_HERDING_SLSV_TOP10"
    factor_name = "SLSV_top10"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "前10大重仓 SLSV (反向)"
    dependencies = (Dependency(F_CLOSE, window=1), Dependency(F_HERD_T10_P, window=SLSV_LOOKBACK), Dependency(F_HERD_T10_N, window=SLSV_LOOKBACK))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_slsv(data, F_HERD_T10_P, F_HERD_T10_N)


class Factor_SLSV_Top20(BaseFactor):
    factor_code = "BF_HERDING_SLSV_TOP20"
    factor_name = "SLSV_top20"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "前20大重仓 SLSV (反向)"
    dependencies = (Dependency(F_CLOSE, window=1), Dependency(F_HERD_T20_P, window=SLSV_LOOKBACK), Dependency(F_HERD_T20_N, window=SLSV_LOOKBACK))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_slsv(data, F_HERD_T20_P, F_HERD_T20_N)


class Factor_SLSV_Top50(BaseFactor):
    factor_code = "BF_HERDING_SLSV_TOP50"
    factor_name = "SLSV_top50"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "前50大重仓 SLSV (反向)"
    dependencies = (Dependency(F_CLOSE, window=1), Dependency(F_HERD_T50_P, window=SLSV_LOOKBACK), Dependency(F_HERD_T50_N, window=SLSV_LOOKBACK))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_slsv(data, F_HERD_T50_P, F_HERD_T50_N)


class Factor_SLSV_Top100(BaseFactor):
    factor_code = "BF_HERDING_SLSV_TOP100"
    factor_name = "SLSV_top100"
    author = "panyue"; version = "0.1.0"; category = "other"; market = "CN_STOCK"
    frequency = "M"; origin = "research_replication"; post_processing = WINSORIZE_POST
    description = "前100大重仓 SLSV (反向)"
    dependencies = (Dependency(F_CLOSE, window=1), Dependency(F_HERD_T100_P, window=SLSV_LOOKBACK), Dependency(F_HERD_T100_N, window=SLSV_LOOKBACK))
    masks = COMMON_MASKS
    def calc(self, data: dict) -> pd.Series: return _calc_slsv(data, F_HERD_T100_P, F_HERD_T100_N)
