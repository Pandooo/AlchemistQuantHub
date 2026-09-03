"""Factor: COMPOSITE_CSP
SPEC: factor/research/panyue/composite_csp/SPEC.md (v0.2.1)
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency

SMOKE_MODE = os.environ.get("AQH_SMOKE") == "1"
BODY_THRESHOLDS = (0.015, 0.03)
SHADOW_THRESHOLD = 0.02
VOLUME_HIGH = 1.2
VOLUME_LOW = 0.8
VOLUME_MA_WINDOW = 20
TRAINING_DAYS = 126 if SMOKE_MODE else 756
FWD_RET_WINDOW = 20
CSP_LOOKBACK = 20
AGG_PERIODS = (1, 2, 3) if SMOKE_MODE else (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)
DEP_WINDOW = 180 if SMOKE_MODE else 850
MIN_PATTERN_SAMPLES = 10
N_KLINE_TYPES = 24
MAX_PATTERN_ID = 3 * N_KLINE_TYPES ** 3

MAT_OPEN = "ricequant_cn_eq_stock_quote_1d_open"
MAT_HIGH = "ricequant_cn_eq_stock_quote_1d_high"
MAT_LOW = "ricequant_cn_eq_stock_quote_1d_low"
MAT_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
MAT_PREVCLOSE = "ricequant_cn_eq_stock_quote_1d_prev_close"
MAT_AMOUNT = "ricequant_cn_eq_stock_quote_1d_total_turnover"
MAT_ADJ_FACTOR = "ricequant_cn_eq_stock_quote_1d_adj_factor"
MAT_INDUSTRY = "ricequant_cn_eq_stock_industry_change_industry_code"
MAT_MKTCAP = "ricequant_cn_eq_stock_valuation_1d_a_share_market_val"

COMMON_DEPENDENCIES = (
    Dependency(MAT_OPEN, window=DEP_WINDOW),
    Dependency(MAT_HIGH, window=DEP_WINDOW),
    Dependency(MAT_LOW, window=DEP_WINDOW),
    Dependency(MAT_CLOSE, window=DEP_WINDOW),
    Dependency(MAT_PREVCLOSE, window=DEP_WINDOW),
    Dependency(MAT_AMOUNT, window=DEP_WINDOW),
    Dependency(MAT_ADJ_FACTOR, window=DEP_WINDOW, sparse_ffill=True),
    Dependency(MAT_INDUSTRY, window=DEP_WINDOW, sparse_ffill=True),
    Dependency(MAT_MKTCAP, window=DEP_WINDOW),
)


class Factor(BaseFactor):
    factor_code = "COMPOSITE_CSP"
    factor_name = "复合K线形态选股因子"
    author = "panyue"
    version = "0.2.1"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    origin = "research_replication"
    description = "基于多周期K线组合形态历史IR的复合CSP选股因子，多维度超额收益标签综合"

    dependencies = COMMON_DEPENDENCIES

    def calc(self, data):
        return _calc_csp(
            data,
            agg_periods=AGG_PERIODS,
            label_names=("market_excess", "industry_excess", "style_residual"),
        )


class BasicCSPWeekly(BaseFactor):
    factor_code = "BASIC_CSP_WEEKLY"
    factor_name = "基础周线CSP诊断因子"
    author = "panyue"
    version = "0.2.1"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    origin = "research_replication"
    description = "原文4.1基础CSP: 连续3根周线形态, 全市场超额收益标签, 用于图表23/24复刻"

    dependencies = COMMON_DEPENDENCIES

    def calc(self, data):
        return _calc_csp(
            data,
            agg_periods=(5,),
            label_names=("market_excess",),
        )


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _calc_csp(data, *, agg_periods, label_names):
    open_ = data[MAT_OPEN].astype(float)
    high = data[MAT_HIGH].astype(float)
    low = data[MAT_LOW].astype(float)
    close = data[MAT_CLOSE].astype(float)
    prev_close = data[MAT_PREVCLOSE].astype(float)
    amount = data[MAT_AMOUNT].astype(float)
    adj_factor = data[MAT_ADJ_FACTOR].astype(float)
    industry_panel = data[MAT_INDUSTRY]
    mktcap_panel = data[MAT_MKTCAP].astype(float)
    industry_latest = industry_panel.iloc[-1]
    mktcap_latest = mktcap_panel.iloc[-1]

    stocks = close.columns
    n = len(close)
    if n < TRAINING_DAYS + FWD_RET_WINDOW + CSP_LOOKBACK + 30:
        return pd.Series(np.nan, index=stocks)

    train_end = n - 1 - FWD_RET_WINDOW
    train_start = max(0, n - 1 - TRAINING_DAYS - FWD_RET_WINDOW)
    lookback_start = n - CSP_LOOKBACK

    ret_close = close * adj_factor
    fwd_ret = ret_close.shift(-FWD_RET_WINDOW) / ret_close - 1
    fwd_train = fwd_ret.iloc[train_start : train_end + 1]
    industry_train = industry_panel.iloc[train_start : train_end + 1]
    mktcap_train = mktcap_panel.iloc[train_start : train_end + 1]
    ma20_amt = amount.rolling(VOLUME_MA_WINDOW, min_periods=10).mean()

    excess_frames = []
    for label_name in label_names:
        if label_name == "market_excess":
            excess_frames.append(_market_excess(fwd_train))
        elif label_name == "industry_excess":
            excess_frames.append(_industry_excess(fwd_train, industry_train))
        elif label_name == "style_residual":
            excess_frames.append(_style_residual(fwd_train, industry_train, mktcap_train))
        else:
            raise ValueError(f"unsupported CSP label: {label_name}")

    patterns = {}
    for period in agg_periods:
        agg = _aggregate_bars(open_, high, low, close, prev_close, amount, period)
        ktype = _classify_kline(*agg[:5])
        vlabel = _volume_label(agg[5], ma20_amt, period)
        patterns[period] = _encode_pattern(ktype, vlabel, period)

    label_csps = []
    for ex in excess_frames:
        csp = np.zeros(len(stocks))
        for period in agg_periods:
            pat = patterns[period]
            ir = _compute_ir_array(
                pat.iloc[train_start : train_end + 1], ex
            )
            csp += _sum_ir_lookback(pat.iloc[lookback_start:], ir)
        label_csps.append(csp)

    composite = pd.Series(np.nanmean(label_csps, axis=0), index=stocks)
    return _neutralize(composite, industry_latest, mktcap_latest)

def _aggregate_bars(open_, high, low, close, prev_close, amount, period):
    if period == 1:
        return open_, high, low, close, prev_close, amount
    return (
        open_.shift(period - 1),
        high.rolling(period, min_periods=period).max(),
        low.rolling(period, min_periods=period).min(),
        close,
        prev_close.shift(period - 1),
        amount.rolling(period, min_periods=period).sum(),
    )


def _classify_kline(agg_open, agg_high, agg_low, agg_close, agg_prev_close):
    o = agg_open.values.astype(float)
    h = agg_high.values.astype(float)
    l = agg_low.values.astype(float)
    c = agg_close.values.astype(float)
    denom = agg_prev_close.values.astype(float).copy()
    denom[denom <= 0] = np.nan

    oc_max = np.maximum(o, c)
    oc_min = np.minimum(o, c)
    body = np.abs(c - o) / denom
    upper = (h - oc_max) / denom
    lower = (oc_min - l) / denom

    direction = np.where(c >= o, 0, 1)
    bsz = np.where(body < BODY_THRESHOLDS[0], 0,
          np.where(body < BODY_THRESHOLDS[1], 1, 2))
    ul = upper >= SHADOW_THRESHOLD
    ll = lower >= SHADOW_THRESHOLD
    stype = np.where(ul & ~ll, 0,
            np.where(ul & ll, 1,
            np.where(~ul & ll, 2, 3)))

    ktype = (direction * 12 + bsz * 4 + stype).astype(float)
    ktype[np.isnan(o) | np.isnan(c) | np.isnan(denom)] = np.nan
    return pd.DataFrame(ktype, index=agg_open.index, columns=agg_open.columns)


def _volume_label(agg_amount, ma20_amt, period):
    denom = ma20_amt.values.astype(float) * period
    ratio = np.divide(
        agg_amount.values.astype(float),
        denom,
        out=np.full_like(denom, np.nan, dtype=float),
        where=np.isfinite(denom) & (denom != 0),
    )
    vl = np.ones_like(ratio)
    vl[ratio > VOLUME_HIGH] = 2.0
    vl[ratio < VOLUME_LOW] = 0.0
    vl[~np.isfinite(ratio)] = np.nan
    return pd.DataFrame(vl, index=agg_amount.index, columns=agg_amount.columns)


def _encode_pattern(ktype_df, vlabel_df, period):
    k1 = ktype_df.shift(2 * period).values
    k2 = ktype_df.shift(period).values
    k3 = ktype_df.values
    vl = vlabel_df.values

    pat = vl * (N_KLINE_TYPES ** 3) + k1 * (N_KLINE_TYPES ** 2) + k2 * N_KLINE_TYPES + k3
    pat[np.isnan(k1) | np.isnan(k2) | np.isnan(k3) | np.isnan(vl)] = np.nan
    return pd.DataFrame(pat, index=ktype_df.index, columns=ktype_df.columns)


def _market_excess(fwd_ret):
    return fwd_ret.sub(fwd_ret.mean(axis=1), axis=0)


def _as_panel(value, index, columns):
    if isinstance(value, pd.Series):
        row = value.reindex(columns)
        vals = np.repeat(row.to_numpy()[None, :], len(index), axis=0)
        return pd.DataFrame(vals, index=index, columns=columns)
    return value.reindex(index=index, columns=columns)


def _industry_excess(fwd_ret, industry):
    result = pd.DataFrame(np.nan, index=fwd_ret.index, columns=fwd_ret.columns)
    industry_panel = _as_panel(industry, fwd_ret.index, fwd_ret.columns)

    for dt in fwd_ret.index:
        y = fwd_ret.loc[dt]
        ind = industry_panel.loc[dt]
        valid = y.notna() & ind.notna()
        if valid.sum() < 10:
            continue
        idx = valid[valid].index
        y_valid = y.loc[idx]
        group_mean = y_valid.groupby(ind.loc[idx].astype(str)).transform("mean")
        result.loc[dt, idx] = y_valid - group_mean

    if result.notna().sum().sum() == 0:
        return _market_excess(fwd_ret)
    return result


def _style_residual(fwd_ret, industry, mktcap):
    result = pd.DataFrame(np.nan, index=fwd_ret.index, columns=fwd_ret.columns)
    industry_panel = _as_panel(industry, fwd_ret.index, fwd_ret.columns)
    mktcap_panel = _as_panel(mktcap, fwd_ret.index, fwd_ret.columns).astype(float)

    for dt in fwd_ret.index:
        y = fwd_ret.loc[dt]
        ind = industry_panel.loc[dt]
        mv = mktcap_panel.loc[dt]
        valid = y.notna() & ind.notna() & mv.notna() & (mv > 0)
        if valid.sum() < 50:
            continue
        idx = valid[valid].index
        groups = ind.loc[idx].astype(str)
        yv = y.loc[idx].astype(float)
        xv = pd.Series(np.log(mv.loc[idx].astype(float).values), index=idx)
        yd = yv - yv.groupby(groups).transform("mean")
        xd = xv - xv.groupby(groups).transform("mean")
        denom = float(np.dot(xd.values, xd.values))
        if not np.isfinite(denom) or denom <= 0:
            continue
        beta = float(np.dot(xd.values, yd.values) / denom)
        result.loc[dt, idx] = yd.values - beta * xd.values

    if result.notna().sum().sum() == 0:
        return _market_excess(fwd_ret)
    return result


def _compute_ir_array(pattern_train, excess_train):
    p = pattern_train.values.ravel()
    r = excess_train.values.ravel()
    ok = np.isfinite(p) & np.isfinite(r)
    p_ok = p[ok].astype(np.int32)
    r_ok = r[ok]

    ir = np.zeros(MAX_PATTERN_ID, dtype=np.float64)
    if len(p_ok) == 0:
        return ir

    df = pd.DataFrame({"p": p_ok, "r": r_ok})
    g = df.groupby("p")["r"]
    mn, sd, ct = g.mean(), g.std(ddof=0), g.count()
    use = (ct >= MIN_PATTERN_SAMPLES) & (sd > 0)
    pids = use[use].index.values
    mask = (pids >= 0) & (pids < MAX_PATTERN_ID)
    ir[pids[mask]] = (mn[use].values / sd[use].values)[mask]
    return ir


def _sum_ir_lookback(pattern_lookback, ir_arr):
    p = pattern_lookback.values
    ok = np.isfinite(p)
    pi = np.zeros(p.shape, dtype=np.int32)
    pi[ok] = p[ok].astype(np.int32).clip(0, MAX_PATTERN_ID - 1)
    return np.where(ok, ir_arr[pi], 0.0).sum(axis=0)


def _neutralize(values, industry, mktcap):
    valid = values.notna() & industry.notna() & mktcap.notna() & (mktcap > 0)
    if valid.sum() < 50:
        return values

    y = values[valid].values
    ind = industry[valid].astype(str)
    dummies = pd.get_dummies(ind, drop_first=True).values.astype(float)
    X = np.column_stack([np.ones(len(y)), dummies, np.log(mktcap[valid].values)])

    try:
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        res = y - X @ beta
    except np.linalg.LinAlgError:
        res = y - y.mean()

    out = pd.Series(np.nan, index=values.index)
    out[valid] = res
    return out
