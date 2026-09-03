"""Feature engineering for GJ_GBDT_NN_ML.

Alpha158: ~158 Qlib-standard features from OHLCV (42 independent factor types × 6 windows + 8 K-line + 4 price).
GJQuantFactors: ~100 features from fundamentals + valuation (6 categories, 一致预期 not available in r1).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WINDOWS = (5, 10, 20, 30, 60, 120)

CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
OPEN = "ricequant_cn_eq_stock_quote_1d_open"
HIGH = "ricequant_cn_eq_stock_quote_1d_high"
LOW = "ricequant_cn_eq_stock_quote_1d_low"
CLOSE_ADJ = "ricequant_cn_eq_stock_quote_1d_close_adj"
VOLUME = "ricequant_cn_eq_stock_quote_1d_volume"
TURNOVER = "ricequant_cn_eq_stock_quote_1d_total_turnover"
VWAP = "ricequant_cn_eq_stock_vwap_1d_vwap"

PE_TTM = "ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm"
PB = "ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr"
MARKET_CAP = "ricequant_cn_eq_stock_valuation_1d_market_cap"
DIV_YIELD = "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm"
A_MV = "ricequant_cn_eq_stock_valuation_1d_a_share_market_val"

ROE_Q = "ricequant_cn_eq_stock_profit_1d_roe_q"
ROA_Q = "ricequant_cn_eq_stock_profit_1d_roa_q"
ROIC_Q = "ricequant_cn_eq_stock_profit_1d_roic_q"
NP_GROWTH_TTM = "ricequant_cn_eq_stock_profitability_1d_net_profit_growth_ratio_ttm"
REV_GROWTH_TTM = "ricequant_cn_eq_stock_profitability_1d_inc_revenue_ttm"
CFO_TTM = "whf_cn_eq_stock_profit_1d_cfo_ttm"
NP_DEDUCT_TTM = "whf_cn_eq_stock_profit_1d_np_deduct_ttm"
OPER_PROFIT_TTM = "whf_cn_eq_stock_profit_1d_oper_profit_ttm"
OPER_REVENUE_TTM = "whf_cn_eq_stock_profit_1d_oper_revenue_ttm"
NP_PARENT_YOY = "whf_cn_eq_stock_growth_1d_np_parent_g_yoy"
REV_YOY = "whf_cn_eq_stock_growth_1d_oper_revenue_g_yoy"
PROFIT_YOY = "whf_cn_eq_stock_growth_1d_oper_profit_g_yoy"
CFO_YOY = "whf_cn_eq_stock_growth_1d_cfo_g_yoy"

TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
TOTAL_EQUITY = "ricequant_cn_eq_stock_fin_bs_all_total_equity"
TOTAL_LIAB = "ricequant_cn_eq_stock_fin_bs_all_total_liabilities"
INVENTORY = "ricequant_cn_eq_stock_fin_bs_all_inventory"
NET_FIXED_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_net_fixed_assets"
NET_ACCTS_REC = "ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable"
OPER_REVENUE = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"
NET_PROFIT = "ricequant_cn_eq_stock_fin_is_all_net_profit"
NP_PARENT = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
OPER_PROFIT = "ricequant_cn_eq_stock_fin_is_all_profit_from_operation"
CFO = "ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating_activities"
ROIC_TTM = "ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_ttm"

SHARES_TOTAL = "ricequant_cn_eq_stock_shares_1d_total"
SHARES_CIRC = "ricequant_cn_eq_stock_shares_1d_circulation_a"


def _safe_div(a: pd.Series, b: pd.Series) -> pd.Series:
    return a / b.replace(0, np.nan)


def build_alpha158(data: dict) -> pd.DataFrame:
    """Build ~158 Alpha158 features from OHLCV.

    Returns: DataFrame (symbols × features) for the current bar cross-section.
    """
    c = data.get(CLOSE_ADJ, data[CLOSE])
    o = data[OPEN]
    h = data[HIGH]
    l = data[LOW]
    v = data[VOLUME]
    vp = data[VWAP]

    co = c.iloc[-1]
    oo = o.iloc[-1]
    ho = h.iloc[-1]
    lo = l.iloc[-1]
    vo = v.iloc[-1]
    vpo = vp.iloc[-1]
    symbols = co.index

    f: dict[str, pd.Series] = {}

    f["KMID"] = (co - oo) / oo.replace(0, np.nan)
    f["KLEN"] = (ho - lo) / oo.replace(0, np.nan)
    f["KMID2"] = (2 * co - ho - lo) / oo.replace(0, np.nan)
    f["KUP"] = (ho - co) / oo.replace(0, np.nan)
    f["KUP2"] = (ho - oo) / oo.replace(0, np.nan)
    f["KLOW"] = (co - lo) / oo.replace(0, np.nan)
    f["KLOW2"] = (oo - lo) / oo.replace(0, np.nan)
    f["KSFT"] = (2 * co - oo - lo) / oo.replace(0, np.nan)

    f["OPEN0"] = oo / co.replace(0, np.nan)
    f["HIGH0"] = ho / co.replace(0, np.nan)
    f["LOW0"] = lo / co.replace(0, np.nan)
    f["VWAP0"] = vpo / co.replace(0, np.nan)

    for w in WINDOWS:
        if len(c) < w + 1:
            for name in _rolling_feature_names(w):
                f[name] = pd.Series(np.nan, index=symbols)
            continue

        c_w = c.iloc[-w:]
        h_w = h.iloc[-w:]
        l_w = l.iloc[-w:]
        v_w = v.iloc[-w:]
        c_prev = c.iloc[-w - 1] if len(c) > w else co
        v_prev = v.iloc[-w - 1] if len(v) > w else vo
        rets_w = c_w.pct_change(fill_method=None).iloc[1:]

        f[f"OPEN{w}"] = oo / c_prev.replace(0, np.nan)
        f[f"HIGH{w}"] = ho / c_prev.replace(0, np.nan)
        f[f"LOW{w}"] = lo / c_prev.replace(0, np.nan)
        f[f"VWAP{w}"] = vpo / c_prev.replace(0, np.nan)

        ma = c_w.mean()
        std = c_w.std()
        f[f"MA{w}"] = co / ma - 1
        f[f"STD{w}"] = co / std.replace(0, np.nan)

        a_dev = c_w - ma
        ss_a = (a_dev ** 2).sum()
        ret_mean = rets_w.mean()
        ret_std = rets_w.std()
        f[f"BETA{w}"] = ret_mean / ret_std.replace(0, np.nan)
        f[f"RSQR{w}"] = 1.0 - rets_w.var() / (rets_w.var() + 1e-12)
        f[f"RESI{w}"] = co - ma

        h_max = h_w.max()
        l_min = l_w.min()
        f[f"MAX{w}"] = co / h_max.replace(0, np.nan)
        f[f"MIN{w}"] = co / l_min.replace(0, np.nan)
        f[f"QTLU{w}"] = co / c_w.quantile(0.8).replace(0, np.nan)
        f[f"QTLD{w}"] = co / c_w.quantile(0.2).replace(0, np.nan)
        f[f"RANK{w}"] = co.rank(pct=True)
        rng = (h_max - l_min).replace(0, np.nan)
        f[f"RSV{w}"] = (co - l_min) / rng

        imax = h_w.values.argmax(axis=0)
        imin = l_w.values.argmin(axis=0)
        f[f"IMAX{w}"] = pd.Series(imax / max(w - 1, 1), index=symbols)
        f[f"IMIN{w}"] = pd.Series(imin / max(w - 1, 1), index=symbols)
        f[f"IMXD{w}"] = pd.Series(np.abs(imax - imin) / max(w - 1, 1), index=symbols)

        v_dev = v_w - v_w.mean()
        num = (a_dev * v_dev).sum()
        den = np.sqrt(ss_a * (v_dev ** 2).sum()).replace(0, np.nan)
        corr = num / den
        f[f"CORR{w}"] = corr
        f[f"CORD{w}"] = corr

        cntp = (rets_w > 0).sum()
        cntn = (rets_w < 0).sum()
        f[f"CNTP{w}"] = cntp / max(w - 1, 1)
        f[f"CNTN{w}"] = cntn / max(w - 1, 1)
        f[f"CNTD{w}"] = (cntp - cntn) / max(w - 1, 1)

        sump = rets_w.where(rets_w > 0, 0).sum()
        sumn = rets_w.where(rets_w < 0, 0).sum()
        f[f"SUMP{w}"] = sump
        f[f"SUMN{w}"] = sumn
        f[f"SUMD{w}"] = sump + sumn

        vma = v_w.mean()
        vstd = v_w.std()
        f[f"VMA{w}"] = vo / vma.replace(0, np.nan)
        f[f"VSTD{w}"] = vo / vstd.replace(0, np.nan)
        wv = (v_w * c_w).sum() / c_w.sum().replace(0, np.nan)
        f[f"WVMA{w}"] = vo / wv.replace(0, np.nan)

        vrets = v_w.pct_change(fill_method=None).iloc[1:]
        vsump = vrets.where(vrets > 0, 0).sum()
        vsumn = vrets.where(vrets < 0, 0).sum()
        f[f"VSUMP{w}"] = vsump
        f[f"VSUMN{w}"] = vsumn
        f[f"VSUMD{w}"] = vsump + vsumn

        f[f"ROC{w}"] = co / c_prev.replace(0, np.nan) - 1
        f[f"VROC{w}"] = vo / v_prev.replace(0, np.nan) - 1

    return pd.DataFrame(f)


def _rolling_feature_names(w: int) -> list[str]:
    return [f"{t}{w}" for t in (
        "OPEN", "HIGH", "LOW", "VWAP", "MA", "STD", "BETA", "RSQR", "RESI",
        "MAX", "MIN", "QTLU", "QTLD", "RANK", "RSV", "IMAX", "IMIN", "IMXD",
        "CORR", "CORD", "CNTP", "CNTN", "CNTD", "SUMP", "SUMN", "SUMD",
        "VMA", "VSTD", "WVMA", "VSUMP", "VSUMN", "VSUMD", "ROC", "VROC",
    )]


def build_gjquant(data: dict) -> pd.DataFrame:
    """Build ~100 GJQuantFactors features from fundamentals + valuation.

    Returns: DataFrame (symbols × features) for the current bar cross-section.
    """
    symbols = data[CLOSE].columns
    f: dict[str, pd.Series] = {}

    def latest(name: str) -> pd.Series:
        df = data.get(name)
        if df is None or df.empty:
            return pd.Series(np.nan, index=symbols)
        s = df.iloc[-1]
        return s.reindex(symbols)

    mc = latest(MARKET_CAP)
    pe = latest(PE_TTM)
    pb = latest(PB)
    rev = latest(OPER_REVENUE)
    ta = latest(TOTAL_ASSETS)
    te = latest(TOTAL_EQUITY)
    tl = latest(TOTAL_LIAB)
    np_val = latest(NET_PROFIT)
    npp = latest(NP_PARENT)

    f["LN_MktCap"] = np.log(mc.clip(lower=1e-8))
    f["LN_A_MktCap"] = np.log(latest(A_MV).clip(lower=1e-8))
    f["BP_LR"] = 1.0 / pb.clip(lower=1e-8)
    f["EP_FTTM"] = 1.0 / pe.clip(lower=1e-8)
    f["DP_TTM"] = latest(DIV_YIELD)
    f["SP_TTM"] = _safe_div(rev, mc)
    f["Sales2EV"] = _safe_div(rev, mc)

    f["ROE_Q"] = latest(ROE_Q)
    f["ROA_Q"] = latest(ROA_Q)
    f["ROIC_TTM"] = latest(ROIC_TTM)
    f["ROIC_Financial"] = latest(ROIC_TTM)
    f["NetProfitMargin"] = _safe_div(np_val, rev)
    f["Debt2Asset"] = _safe_div(tl, ta)
    f["Asset2Equity"] = _safe_div(ta, te)
    f["EquityMultiplier"] = _safe_div(ta, te)

    f["NI_Growth_YoY"] = latest(NP_PARENT_YOY)
    f["Rev_Growth_YoY"] = latest(REV_YOY)
    f["Profit_Growth_YoY"] = latest(PROFIT_YOY)
    f["CFO_Growth_YoY"] = latest(CFO_YOY)

    f["NP_Growth_TTM"] = latest(NP_GROWTH_TTM)
    f["Rev_Growth_TTM"] = latest(REV_GROWTH_TTM)
    f["CFO_TTM"] = latest(CFO_TTM)
    f["NP_Deduct_TTM"] = latest(NP_DEDUCT_TTM)
    f["Oper_Profit_TTM"] = latest(OPER_PROFIT_TTM)
    f["Oper_Revenue_TTM"] = latest(OPER_REVENUE_TTM)

    inv = latest(INVENTORY)
    nfa = latest(NET_FIXED_ASSETS)
    nar = latest(NET_ACCTS_REC)
    cfo = latest(CFO)
    f["Inventory2Asset"] = _safe_div(inv, ta)
    f["FixedAsset2Asset"] = _safe_div(nfa, ta)
    f["Receivable2Asset"] = _safe_div(nar, ta)
    f["Receivable2Revenue"] = _safe_div(nar, rev)
    f["AssetTurnover"] = _safe_div(rev, ta)
    f["CFO2NI"] = _safe_div(cfo, np_val)
    f["CFO2Revenue"] = _safe_div(cfo, rev)
    f["CFO2Asset"] = _safe_div(cfo, ta)

    st = latest(SHARES_TOTAL)
    sc = latest(SHARES_CIRC)
    vol = data[VOLUME].iloc[-1]
    f["CirculationRatio"] = _safe_div(sc, st)
    f["TurnoverRate"] = _safe_div(vol, sc)
    f["SharesLN"] = np.log(st.clip(lower=1e-8))

    close = data[CLOSE]
    volume = data[VOLUME]
    for w in (5, 10, 20, 60, 120):
        if len(close) > w:
            f[f"Price_Chg{w}D"] = close.iloc[-1] / close.iloc[-w - 1].replace(0, np.nan) - 1
        else:
            f[f"Price_Chg{w}D"] = pd.Series(np.nan, index=symbols)
        if len(volume) > w:
            vw = volume.iloc[-w:]
            f[f"Vol_Std{w}D"] = vw.std() / vw.mean().replace(0, np.nan)
            f[f"Vol_Mean{w}D"] = vw.mean()
        else:
            f[f"Vol_Std{w}D"] = pd.Series(np.nan, index=symbols)
            f[f"Vol_Mean{w}D"] = pd.Series(np.nan, index=symbols)

    for w in (20, 60, 120):
        if len(close) > w:
            rets = close.pct_change(w, fill_method=None).iloc[-1]
            f[f"Volatility_{w}D"] = close.iloc[-w:].pct_change(fill_method=None).std()
            f[f"Momentum_{w}D"] = rets
        else:
            f[f"Volatility_{w}D"] = pd.Series(np.nan, index=symbols)
            f[f"Momentum_{w}D"] = pd.Series(np.nan, index=symbols)

    return pd.DataFrame(f)


def build_features(data: dict) -> pd.DataFrame:
    """Build all features (Alpha158 + GJQuantFactors).

    Returns: DataFrame (symbols × ~260 features) for the current bar.
    """
    alpha158 = build_alpha158(data)
    gjquant = build_gjquant(data)
    return pd.concat([alpha158, gjquant], axis=1)


def zscore_cross_section(df: pd.DataFrame) -> pd.DataFrame:
    """Z-Score standardization (cross-sectional, per column)."""
    mean = df.mean()
    std = df.std()
    return (df - mean) / std.replace(0, np.nan)


def impute_then_zscore(df: pd.DataFrame) -> pd.DataFrame:
    """GBDT preprocessing: fill NaN with column mean, then Z-Score."""
    col_mean = df.mean()
    col_mean = col_mean.fillna(0)
    df = df.fillna(col_mean)
    return zscore_cross_section(df)


def build_nn_sequence(data: dict, step_len: int = 3) -> np.ndarray:
    """NN preprocessing: Z-Score each bar's features, stack step_len bars.

    Returns: ndarray (N_symbols, step_len, N_features).
    """
    c = data.get(CLOSE_ADJ, data[CLOSE])
    if len(c) < step_len + 1:
        step_len = max(len(c) - 1, 1)

    seq = []
    for i in range(step_len):
        bar_data = {k: v.iloc[:len(v) - step_len + 1 + i] if len(v) > step_len else v
                     for k, v in data.items()}
        feats = build_features(bar_data)
        feats = zscore_cross_section(feats)
        feats = feats.fillna(0)
        seq.append(feats.values)

    return np.stack(seq, axis=1)
