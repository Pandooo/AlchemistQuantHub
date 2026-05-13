import numpy as np
import pandas as pd

from quant_core.factor.legacy import BaseFactor, Dependency


BODY_THRESHOLDS = (0.015, 0.03)
SHADOW_THRESHOLD = 0.02
VOLUME_HIGH = 1.2
VOLUME_LOW = 0.8
VOLUME_MA_WINDOW = 20
CSP_WINDOW = 20
MIN_VALID_OBS = 10
AGG_PERIODS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)


MAT_OPEN = "gild_cn_eq_stock_quote_1d_open_price"
MAT_HIGH = "gild_cn_eq_stock_quote_1d_high_price"
MAT_LOW = "gild_cn_eq_stock_quote_1d_low_price"
MAT_CLOSE = "gild_cn_eq_stock_quote_1d_close_price"
MAT_PREVCLOSE = "gild_cn_eq_stock_quote_1d_prev_close"
MAT_AMOUNT = "gild_cn_eq_stock_quote_1d_turnover_value"
MAT_MKTCAP = "ricequant_cn_eq_stock_valuation_1d_a_share_market_val"


class Factor(BaseFactor):
    factor_code = "KLINE_CSP_PROXY"
    factor_name = "K线形态CSP代理因子"
    author = "lty"
    version = "0.3.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "基于多周期K线形态、成交额状态和20日累积的CSP代理因子，并做流通市值中性化。"
    dependencies = (
        Dependency(MAT_OPEN, window=60),
        Dependency(MAT_HIGH, window=60),
        Dependency(MAT_LOW, window=60),
        Dependency(MAT_CLOSE, window=60),
        Dependency(MAT_PREVCLOSE, window=60),
        Dependency(MAT_AMOUNT, window=60),
        Dependency(MAT_MKTCAP, window=1),
    )

    def calc(self, data):
        open_ = data[MAT_OPEN].astype(float)
        high = data[MAT_HIGH].astype(float)
        low = data[MAT_LOW].astype(float)
        close = data[MAT_CLOSE].astype(float)
        prev_close = data[MAT_PREVCLOSE].astype(float)
        amount = data[MAT_AMOUNT].astype(float)
        mkt_cap = data[MAT_MKTCAP].iloc[-1].astype(float)

        period_scores = []
        for period in AGG_PERIODS:
            current = _compute_period_signal(
                open_=open_,
                high=high,
                low=low,
                close=close,
                prev_close=prev_close,
                amount=amount,
                period=period,
            )
            period_scores.append(_cross_sectional_zscore(_winsorize_mad(current)))

        composite = pd.concat(period_scores, axis=1).mean(axis=1)
        composite = _neutralize_size(composite, mkt_cap)
        composite = _winsorize_mad(composite)
        return _cross_sectional_zscore(composite)


def _compute_period_signal(
    open_: pd.DataFrame,
    high: pd.DataFrame,
    low: pd.DataFrame,
    close: pd.DataFrame,
    prev_close: pd.DataFrame,
    amount: pd.DataFrame,
    period: int,
) -> pd.Series:
    agg_open, agg_high, agg_low, agg_close, agg_prev_close, agg_amount = _aggregate_bars(
        open_=open_,
        high=high,
        low=low,
        close=close,
        prev_close=prev_close,
        amount=amount,
        period=period,
    )

    denom = agg_prev_close.where(agg_prev_close > 0)
    oc_max = pd.DataFrame(
        np.maximum(agg_open.values, agg_close.values),
        index=agg_open.index,
        columns=agg_open.columns,
    )
    oc_min = pd.DataFrame(
        np.minimum(agg_open.values, agg_close.values),
        index=agg_open.index,
        columns=agg_open.columns,
    )

    body = (agg_close - agg_open).abs().divide(denom)
    upper_shadow = (agg_high - oc_max).divide(denom)
    lower_shadow = (oc_min - agg_low).divide(denom)

    direction = pd.DataFrame(
        np.where(agg_close.values >= agg_open.values, 1.0, -1.0),
        index=agg_close.index,
        columns=agg_close.columns,
    )
    invalid_direction = agg_open.isna() | agg_close.isna()
    direction[invalid_direction] = np.nan

    body_size = pd.DataFrame(0.0, index=body.index, columns=body.columns)
    body_size[body >= BODY_THRESHOLDS[0]] = 1.0
    body_size[body >= BODY_THRESHOLDS[1]] = 2.0
    body_size[body.isna()] = np.nan

    upper_long = pd.DataFrame(
        np.where(upper_shadow.values >= SHADOW_THRESHOLD, 1.0, 0.0),
        index=upper_shadow.index,
        columns=upper_shadow.columns,
    )
    upper_long[upper_shadow.isna()] = np.nan
    lower_long = pd.DataFrame(
        np.where(lower_shadow.values >= SHADOW_THRESHOLD, 1.0, 0.0),
        index=lower_shadow.index,
        columns=lower_shadow.columns,
    )
    lower_long[lower_shadow.isna()] = np.nan

    single_score = direction * (1.0 + body_size) + 0.5 * (lower_long - upper_long)

    ma_amount = amount.rolling(VOLUME_MA_WINDOW, min_periods=MIN_VALID_OBS).mean()
    volume_ratio = agg_amount.divide(ma_amount * period)
    volume_multiplier = pd.DataFrame(1.0, index=volume_ratio.index, columns=volume_ratio.columns)
    volume_multiplier[volume_ratio > VOLUME_HIGH] = 1.25
    volume_multiplier[volume_ratio < VOLUME_LOW] = 0.75
    volume_multiplier[volume_ratio.isna()] = np.nan

    k1 = single_score.shift(2 * period)
    k2 = single_score.shift(period)
    k3 = single_score
    combo_score = (0.5 * k1 + 1.0 * k2 + 1.5 * k3) * volume_multiplier
    invalid_combo = k1.isna() | k2.isna() | k3.isna() | volume_multiplier.isna()
    combo_score[invalid_combo] = np.nan

    csp_proxy = combo_score.rolling(CSP_WINDOW, min_periods=MIN_VALID_OBS).mean() * CSP_WINDOW
    return csp_proxy.iloc[-1].replace([np.inf, -np.inf], np.nan)


def _aggregate_bars(
    open_: pd.DataFrame,
    high: pd.DataFrame,
    low: pd.DataFrame,
    close: pd.DataFrame,
    prev_close: pd.DataFrame,
    amount: pd.DataFrame,
    period: int,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if period == 1:
        return open_, high, low, close, prev_close, amount

    agg_open = open_.shift(period - 1)
    agg_high = high.rolling(period, min_periods=period).max()
    agg_low = low.rolling(period, min_periods=period).min()
    agg_close = close
    agg_prev_close = prev_close.shift(period - 1)
    agg_amount = amount.rolling(period, min_periods=period).sum()
    return agg_open, agg_high, agg_low, agg_close, agg_prev_close, agg_amount


def _neutralize_size(signal: pd.Series, mkt_cap: pd.Series) -> pd.Series:
    result = pd.Series(np.nan, index=signal.index, dtype=float)
    valid = signal.notna() & mkt_cap.notna() & (mkt_cap > 0)
    if valid.sum() < 3:
        return signal

    x = np.log(mkt_cap.loc[valid].astype(float))
    y = signal.loc[valid].astype(float)
    x_std = x.std(ddof=0)
    if pd.isna(x_std) or x_std == 0:
        result.loc[valid] = y - y.mean()
        return result

    x = (x - x.mean()) / x_std
    design = np.column_stack([np.ones(len(x)), x.values])
    beta, _, _, _ = np.linalg.lstsq(design, y.values, rcond=None)
    result.loc[valid] = y.values - design @ beta
    return result


def _winsorize_mad(series: pd.Series, n_sigma: float = 5.0) -> pd.Series:
    series = series.astype(float).replace([np.inf, -np.inf], np.nan)
    valid = series.dropna()
    if len(valid) < 3:
        return series

    median = valid.median()
    mad = (valid - median).abs().median()
    if pd.isna(mad) or mad == 0:
        return series

    scale = 1.4826 * mad
    lower = median - n_sigma * scale
    upper = median + n_sigma * scale
    return series.clip(lower=lower, upper=upper)


def _cross_sectional_zscore(series: pd.Series) -> pd.Series:
    series = series.astype(float).replace([np.inf, -np.inf], np.nan)
    valid = series.dropna()
    if len(valid) < 2:
        return pd.Series(np.nan, index=series.index, dtype=float)

    std = valid.std(ddof=0)
    if pd.isna(std) or std == 0:
        return pd.Series(np.nan, index=series.index, dtype=float)

    return (series - valid.mean()) / std
