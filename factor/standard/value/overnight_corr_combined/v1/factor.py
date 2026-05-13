import numpy as np
import pandas as pd

from quant_core.factor.legacy import BaseFactor, Dependency


LOOKBACKS = (21, 60)
TOP_K = 50
MIN_VALID_STOCKS = TOP_K * 2


MAT_CLOSE = "gild_cn_eq_stock_quote_1d_close_price"
MAT_OPEN = "gild_cn_eq_stock_quote_1d_open_price"
MAT_PREVCLOSE = "gild_cn_eq_stock_quote_1d_prev_close"


class Factor(BaseFactor):
    factor_code = "OVERNIGHT_CORR_COMBINED"
    factor_name = "隔夜相关性组合因子"
    author = "lty"
    version = "0.3.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "复现隔夜相关性研究中的 corr_combined1，并对 21/60 日窗口做等权融合。"
    dependencies = (
        Dependency(MAT_CLOSE, window=60),
        Dependency(MAT_OPEN, window=60),
        Dependency(MAT_PREVCLOSE, window=60),
    )

    def calc(self, data):
        close = data[MAT_CLOSE].astype(float)
        open_ = data[MAT_OPEN].astype(float)
        prev_close = data[MAT_PREVCLOSE].astype(float)

        close = close.where(close > 0)
        open_ = open_.where(open_ > 0)
        prev_close = prev_close.where(prev_close > 0)

        ret_cc = close.divide(prev_close) - 1.0
        ret_day = close.divide(open_) - 1.0
        ret_on = (1.0 + ret_cc).divide(1.0 + ret_day) - 1.0

        ret_cc = ret_cc.replace([np.inf, -np.inf], np.nan)
        ret_day = ret_day.replace([np.inf, -np.inf], np.nan)
        ret_on = ret_on.replace([np.inf, -np.inf], np.nan)

        period_scores = []
        for lookback in LOOKBACKS:
            current = _compute_corr_combined(
                ret_cc=ret_cc,
                ret_day=ret_day,
                ret_on=ret_on,
                lookback=lookback,
                top_k=TOP_K,
            )
            period_scores.append(_cross_sectional_zscore(_winsorize_mad(current)))

        composite = pd.concat(period_scores, axis=1).mean(axis=1)
        composite = _winsorize_mad(composite)
        return _cross_sectional_zscore(composite)


def _compute_corr_combined(
    ret_cc: pd.DataFrame,
    ret_day: pd.DataFrame,
    ret_on: pd.DataFrame,
    lookback: int,
    top_k: int,
) -> pd.Series:
    result = pd.Series(np.nan, index=ret_cc.columns, dtype=float)

    cc_window = ret_cc.iloc[-lookback:]
    day_window = ret_day.iloc[-lookback:]
    on_window = ret_on.iloc[-lookback:]

    valid_mask = (
        cc_window.notna().all(axis=0)
        & day_window.notna().all(axis=0)
        & on_window.notna().all(axis=0)
    )
    stocks = valid_mask.index[valid_mask]
    if len(stocks) < MIN_VALID_STOCKS:
        return result

    cc_values = cc_window.loc[:, stocks].to_numpy(dtype=np.float32, copy=True)
    day_values = day_window.loc[:, stocks].to_numpy(dtype=np.float32, copy=True)
    on_values = on_window.loc[:, stocks].to_numpy(dtype=np.float32, copy=True)

    corr_all = _corr_matrix(cc_values)
    cross_corr = _cross_corr_matrix(on_values, day_values)

    n_stocks = len(stocks)
    if n_stocks <= 1:
        return result

    np.fill_diagonal(corr_all, np.nan)
    np.fill_diagonal(cross_corr, np.nan)

    k = min(top_k, n_stocks - 1)
    if k <= 0:
        return result

    corr_for_top = np.where(np.isnan(corr_all), -np.inf, corr_all)
    top_idx = np.argpartition(corr_for_top, n_stocks - k, axis=1)[:, -k:]
    top_mean = np.nanmean(np.take_along_axis(corr_all, top_idx, axis=1), axis=1)

    cross_for_bottom = np.where(np.isnan(cross_corr), np.inf, cross_corr).T
    bottom_idx = np.argpartition(cross_for_bottom, k - 1, axis=1)[:, :k]
    bottom_mean = np.nanmean(np.take_along_axis(corr_all, bottom_idx, axis=1), axis=1)

    combined = 0.5 * top_mean + 0.5 * bottom_mean
    result.loc[stocks] = combined.astype(float)
    return result.replace([np.inf, -np.inf], np.nan)


def _corr_matrix(values: np.ndarray) -> np.ndarray:
    centered = values - values.mean(axis=0, keepdims=True)
    norms = np.sqrt((centered ** 2).sum(axis=0))
    valid = norms > 1e-12

    normalized = np.zeros_like(centered)
    normalized[:, valid] = centered[:, valid] / norms[valid]

    corr = normalized.T @ normalized
    invalid_pairs = (~valid[:, None]) | (~valid[None, :])
    corr[invalid_pairs] = np.nan
    return corr


def _cross_corr_matrix(x_values: np.ndarray, y_values: np.ndarray) -> np.ndarray:
    x_centered = x_values - x_values.mean(axis=0, keepdims=True)
    y_centered = y_values - y_values.mean(axis=0, keepdims=True)

    x_norms = np.sqrt((x_centered ** 2).sum(axis=0))
    y_norms = np.sqrt((y_centered ** 2).sum(axis=0))
    x_valid = x_norms > 1e-12
    y_valid = y_norms > 1e-12

    x_normalized = np.zeros_like(x_centered)
    y_normalized = np.zeros_like(y_centered)
    x_normalized[:, x_valid] = x_centered[:, x_valid] / x_norms[x_valid]
    y_normalized[:, y_valid] = y_centered[:, y_valid] / y_norms[y_valid]

    corr = x_normalized.T @ y_normalized
    invalid_pairs = (~x_valid[:, None]) | (~y_valid[None, :])
    corr[invalid_pairs] = np.nan
    return corr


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
