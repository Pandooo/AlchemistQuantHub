"""Factor: COMPOSITE_CSP
SPEC: factor/research/panyue/composite_csp/SPEC.md (v0.1.0)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency

BODY_THRESHOLDS = (0.015, 0.03)
SHADOW_THRESHOLD = 0.02
VOLUME_HIGH = 1.2
VOLUME_LOW = 0.8
VOLUME_MA_WINDOW = 20
TRAINING_DAYS = 756
FWD_RET_WINDOW = 20
CSP_LOOKBACK = 20
AGG_PERIODS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)
MIN_PATTERN_SAMPLES = 10
N_KLINE_TYPES = 24
MAX_PATTERN_ID = 3 * N_KLINE_TYPES ** 3

MAT_OPEN = "ricequant_cn_eq_stock_quote_1d_open"
MAT_HIGH = "ricequant_cn_eq_stock_quote_1d_high"
MAT_LOW = "ricequant_cn_eq_stock_quote_1d_low"
MAT_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
MAT_PREVCLOSE = "ricequant_cn_eq_stock_quote_1d_prev_close"
MAT_AMOUNT = "ricequant_cn_eq_stock_quote_1d_total_turnover"
MAT_INDUSTRY = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
MAT_MKTCAP = "ricequant_cn_eq_stock_valuation_1d_a_share_market_val"


class Factor(BaseFactor):
    factor_code = "COMPOSITE_CSP"
    factor_name = "复合K线形态选股因子"
    author = "panyue"
    version = "0.1.0"
    category = 'other'
    market = "CN_STOCK"
    frequency = "M"
    origin = "research_replication"
    description = "基于多周期K线组合形态历史IR的复合CSP选股因子，多维度超额收益标签综合"

    dependencies = (
        Dependency(MAT_OPEN, window=850),
        Dependency(MAT_HIGH, window=850),
        Dependency(MAT_LOW, window=850),
        Dependency(MAT_CLOSE, window=850),
        Dependency(MAT_PREVCLOSE, window=850),
        Dependency(MAT_AMOUNT, window=850),
        Dependency(MAT_INDUSTRY, window=1, sparse_ffill=True),
        Dependency(MAT_MKTCAP, window=1),
    )

    def calc(self, data):
        open_ = data[MAT_OPEN].astype(float)
        high = data[MAT_HIGH].astype(float)
        low = data[MAT_LOW].astype(float)
        close = data[MAT_CLOSE].astype(float)
        prev_close = data[MAT_PREVCLOSE].astype(float)
        amount = data[MAT_AMOUNT].astype(float)
        industry = data[MAT_INDUSTRY].iloc[-1]
        mktcap = data[MAT_MKTCAP].iloc[-1].astype(float)

        stocks = close.columns
        n = len(close)
        if n < TRAINING_DAYS + FWD_RET_WINDOW + CSP_LOOKBACK + 30:
            return pd.Series(np.nan, index=stocks)

        train_end = n - 1 - FWD_RET_WINDOW
        train_start = max(0, n - 1 - TRAINING_DAYS - FWD_RET_WINDOW)
        lookback_start = n - CSP_LOOKBACK

        fwd_ret = close.shift(-FWD_RET_WINDOW) / close - 1
        fwd_train = fwd_ret.iloc[train_start : train_end + 1]
        ma20_amt = amount.rolling(VOLUME_MA_WINDOW, min_periods=10).mean()

        excess = (
            _market_excess(fwd_train),
            _industry_excess(fwd_train, industry),
            _style_residual(fwd_train, industry, mktcap),
        )

        patterns = {}
        for period in AGG_PERIODS:
            agg = _aggregate_bars(open_, high, low, close, prev_close, amount, period)
            ktype = _classify_kline(*agg[:5])
            vlabel = _volume_label(agg[5], ma20_amt, period)
            patterns[period] = _encode_pattern(ktype, vlabel, period)

        label_csps = []
        for ex in excess:
            csp = np.zeros(len(stocks))
            for period in AGG_PERIODS:
                pat = patterns[period]
                ir = _compute_ir_array(
                    pat.iloc[train_start : train_end + 1], ex
                )
                csp += _sum_ir_lookback(pat.iloc[lookback_start:], ir)
            label_csps.append(csp)

        composite = pd.Series(np.nanmean(label_csps, axis=0), index=stocks)
        return _neutralize(composite, industry, mktcap)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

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
    ratio = agg_amount.values / (ma20_amt.values * period)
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


def _industry_excess(fwd_ret, industry):
    ind_valid = industry.dropna()
    common = fwd_ret.columns.intersection(ind_valid.index)
    if len(common) < 10:
        return _market_excess(fwd_ret)

    ind = ind_valid[common].astype(int)
    cats = ind.unique()
    idx_map = {c: i for i, c in enumerate(cats)}
    si = np.array([idx_map[c] for c in ind.values])

    oh = np.zeros((len(common), len(cats)))
    oh[np.arange(len(common)), si] = 1.0

    vals = fwd_ret[common].values
    filled = np.where(np.isfinite(vals), vals, 0.0)
    cnt = np.isfinite(vals).astype(float) @ oh
    cnt[cnt == 0] = 1
    gmean = (filled @ oh) / cnt
    smean = gmean[:, si]

    result = pd.DataFrame(np.nan, index=fwd_ret.index, columns=fwd_ret.columns)
    result[common] = np.where(np.isfinite(vals), vals - smean, np.nan)
    return result


def _style_residual(fwd_ret, industry, mktcap):
    valid_mask = industry.notna() & mktcap.notna() & (mktcap > 0)
    common = fwd_ret.columns.intersection(valid_mask[valid_mask].index)
    if len(common) < 50:
        return _market_excess(fwd_ret)

    ind = industry[common].astype(int)
    dummies = pd.get_dummies(ind, drop_first=True).values.astype(float)
    log_mv = np.log(mktcap[common].values)
    X = np.column_stack([np.ones(len(common)), dummies, log_mv])

    vals = fwd_ret[common].values
    res = np.full_like(vals, np.nan)
    min_obs = X.shape[1] + 10
    for t in range(len(vals)):
        y = vals[t]
        ok = np.isfinite(y)
        if ok.sum() < min_obs:
            continue
        beta, *_ = np.linalg.lstsq(X[ok], y[ok], rcond=None)
        res[t, ok] = y[ok] - X[ok] @ beta

    result = pd.DataFrame(np.nan, index=fwd_ret.index, columns=fwd_ret.columns)
    result[common] = res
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
    pi = np.where(ok, p.astype(np.int32).clip(0, MAX_PATTERN_ID - 1), 0)
    return np.where(ok, ir_arr[pi], 0.0).sum(axis=0)


def _neutralize(values, industry, mktcap):
    valid = values.notna() & industry.notna() & mktcap.notna() & (mktcap > 0)
    if valid.sum() < 50:
        return values

    y = values[valid].values
    ind = industry[valid].astype(int)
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
