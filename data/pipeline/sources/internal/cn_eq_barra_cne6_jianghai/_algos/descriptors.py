"""
Barra CNE6 描述变量计算。

所有描述变量公式来自 SPEC v1.1 附录。
输入/输出: (date × stock) DataFrame。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from .algo_config import *


# ── 工具函数 ──────────────────────────────────────────

def _safe_nanmean(a, axis=None, keepdims=False):
    """nanmean that returns NaN for all-NaN slices (numpy 2.x compat)."""
    a = np.asarray(a, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        cnt = np.sum(~np.isnan(a), axis=axis, keepdims=keepdims).astype(np.float64)
        s = np.nansum(a, axis=axis, keepdims=keepdims)
        return np.where(cnt == 0, np.nan, s / cnt)


def _safe_nanstd(a, axis=None, ddof=1):
    """nanstd that returns NaN for all-NaN or single-value slices."""
    a = np.asarray(a, dtype=np.float64)
    mean = _safe_nanmean(a, axis=axis, keepdims=True)
    cnt = np.sum(~np.isnan(a), axis=axis).astype(np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        denom = np.where(cnt <= ddof, np.nan, cnt - ddof)
        var = np.nansum((a - mean) ** 2, axis=axis) / denom
    return np.sqrt(var)


def _exp_weights(window: int, halflife: int) -> np.ndarray:
    """生成指数衰减权重 (最近的权重最大)。"""
    lam = 0.5 ** (1.0 / halflife)
    w = lam ** np.arange(window - 1, -1, -1, dtype=np.float64)
    return w / w.sum()


def _exp_weights_unnorm(window: int, halflife: int) -> np.ndarray:
    """未归一化的指数衰减权重。"""
    lam = 0.5 ** (1.0 / halflife)
    return lam ** np.arange(window - 1, -1, -1, dtype=np.float64)


def _lag_and_avg(series_panel: pd.DataFrame, lag: int, avg_window: int) -> pd.DataFrame:
    """滞后 lag 日后，在 avg_window 内取等权平均。"""
    shifted = series_panel.shift(lag)
    return shifted.rolling(window=avg_window, min_periods=1).mean()


# ── 1. Size ───────────────────────────────────────────

def calc_lncap(total_mv: pd.DataFrame) -> pd.DataFrame:
    """LNCAP = ln(总市值) 📖附录p41"""
    return np.log(total_mv.replace(0, np.nan))


def calc_midcap(lncap: pd.DataFrame, circ_mv: pd.DataFrame) -> pd.DataFrame:
    """MIDCAP = LNCAP³ 对 LNCAP 加权回归正交, 取残差 📖附录p40

    正交化在 preprocessing 中执行，这里只计算 LNCAP³。
    """
    return lncap ** 3


# ── 2. Beta / Residual Volatility ─────────────────────

def calc_hbeta_hsigma(
    stock_returns: pd.DataFrame,
    market_returns: pd.Series,
    min_obs_abs: int = 20,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """HBETA = 加权回归β, HSIGMA = 残差σ 📖附录p39,p41

    窗口 504 日, 半衰期 252 日. 对齐 Barra 官方动态窗口:
    IPO < 504 天的股票, 用实际可得历史 (至少 min_obs_abs 天) 计算;
    权重从 weights 最后 actual_window 个取 (最新日期权重最大).

    向量化: 内层股票循环用矩阵运算替代.
    """
    window = BETA_WINDOW
    halflife = BETA_HALFLIFE
    weights = _exp_weights(window, halflife)  # (window,)

    dates = stock_returns.index
    stocks = stock_returns.columns
    n_dates = len(dates)
    n_stocks = len(stocks)

    mkt = market_returns.reindex(dates).values  # (n_dates,)
    stk = stock_returns.values  # (n_dates, n_stocks)

    beta_arr = np.full((n_dates, n_stocks), np.nan)
    sigma_arr = np.full((n_dates, n_stocks), np.nan)

    for i in range(min_obs_abs, n_dates):
        start = max(0, i - window)
        actual_window = i - start
        # 权重: 取 weights 的尾部 (最新日期权重最大)
        w_full = weights[-actual_window:]

        mkt_slice = mkt[start:i]  # (actual_window,)
        valid_mkt = np.isfinite(mkt_slice)
        if valid_mkt.sum() < min_obs_abs:
            continue

        w = w_full.copy()
        w[~valid_mkt] = 0
        w_sum = w.sum()
        if w_sum < 1e-10:
            continue
        w_norm = w / w_sum  # (actual_window,)

        mkt_w = np.where(valid_mkt, mkt_slice, 0.0)
        mkt_mean = w_norm @ mkt_w
        mkt_demean = mkt_w - mkt_mean
        var_mkt = w_norm @ (mkt_demean ** 2)
        if var_mkt < 1e-16:
            continue

        # 全部股票矩阵运算 (actual_window, n_stocks)
        stk_slice = stk[start:i]
        valid_stk = np.isfinite(stk_slice)  # (actual_window, n_stocks)
        valid_both = valid_stk & valid_mkt[:, None]
        obs_count = valid_both.sum(axis=0)  # (n_stocks,)
        enough = obs_count >= min_obs_abs  # 每只股票独立判定

        if not enough.any():
            continue

        # 逐股票权重归一化 (缺失处权重为0)
        w_mat = np.where(valid_both, w_full[:, None], 0.0)
        w_mat_sum = w_mat.sum(axis=0, keepdims=True)
        w_mat_sum = np.where(w_mat_sum > 1e-10, w_mat_sum, 1.0)
        w_mat_norm = w_mat / w_mat_sum

        stk_filled = np.where(valid_both, stk_slice, 0.0)
        stk_mean = (w_mat_norm * stk_filled).sum(axis=0)

        cov_sm = (w_mat_norm * (stk_filled - stk_mean[None, :]) * mkt_demean[:, None]).sum(axis=0)
        beta_vec = cov_sm / var_mkt
        alpha_vec = stk_mean - beta_vec * mkt_mean

        predicted = alpha_vec[None, :] + beta_vec[None, :] * mkt_w[:, None]
        resid = np.where(valid_both, stk_filled - predicted, 0.0)
        hsig_vec = np.sqrt((w_mat_norm * resid ** 2).sum(axis=0))

        beta_arr[i, enough] = beta_vec[enough]
        sigma_arr[i, enough] = hsig_vec[enough]

    hbeta = pd.DataFrame(beta_arr, index=dates, columns=stocks)
    hsigma = pd.DataFrame(sigma_arr, index=dates, columns=stocks)
    return hbeta, hsigma


def calc_halpha_from_beta(
    stock_returns: pd.DataFrame,
    market_returns: pd.Series,
    hbeta: pd.DataFrame,
    min_obs_abs: int = 20,
) -> pd.DataFrame:
    """HALPHA = HBETA 回归截距项 📖附录p40, 动态窗口对齐 Barra 官方.

    α = E[r_s] - β · E[r_m], 窗口 504 日指数加权, 历史不足则用可得长度.
    滞后 11 日, 11 日窗口等权平均.
    """
    window = BETA_WINDOW
    halflife = BETA_HALFLIFE
    weights = _exp_weights(window, halflife)

    dates = stock_returns.index
    stocks = stock_returns.columns
    n_dates = len(dates)
    mkt = market_returns.reindex(dates).values
    stk = stock_returns.values
    beta_vals = hbeta.values

    raw_arr = np.full((n_dates, len(stocks)), np.nan)

    for i in range(min_obs_abs, n_dates):
        start = max(0, i - window)
        actual_window = i - start
        w_full = weights[-actual_window:]

        mkt_slice = mkt[start:i]
        valid_mkt = np.isfinite(mkt_slice)
        if valid_mkt.sum() < min_obs_abs:
            continue

        w = w_full.copy()
        w[~valid_mkt] = 0
        if w.sum() < 1e-10:
            continue
        w_norm = w / w.sum()
        mkt_w = np.where(valid_mkt, mkt_slice, 0.0)
        mkt_mean = w_norm @ mkt_w

        stk_slice = stk[start:i]
        valid_both = np.isfinite(stk_slice) & valid_mkt[:, None]
        obs_count = valid_both.sum(axis=0)
        enough = obs_count >= min_obs_abs

        w_mat = np.where(valid_both, w_full[:, None], 0.0)
        w_mat_sum = w_mat.sum(axis=0, keepdims=True)
        w_mat_sum = np.where(w_mat_sum > 1e-10, w_mat_sum, 1.0)
        w_mat_norm = w_mat / w_mat_sum

        stk_filled = np.where(valid_both, stk_slice, 0.0)
        stk_mean = (w_mat_norm * stk_filled).sum(axis=0)

        beta_row = beta_vals[i]
        valid_beta = np.isfinite(beta_row) & enough
        raw_arr[i, valid_beta] = stk_mean[valid_beta] - beta_row[valid_beta] * mkt_mean

    raw = pd.DataFrame(raw_arr, index=dates, columns=stocks)
    return _lag_and_avg(raw, HALPHA_LAG, HALPHA_AVG_WINDOW)


def calc_dastd(stock_returns: pd.DataFrame, min_obs_abs: int = 20) -> pd.DataFrame:
    """DASTD = 加权日收益率标准差 📖附录p41, 动态窗口对齐 Barra 官方.

    窗口 252 日, 半衰期 42 日; 历史不足则用可得长度.
    """
    window = DASTD_WINDOW
    halflife = DASTD_HALFLIFE
    weights = _exp_weights(window, halflife)

    dates = stock_returns.index
    stocks = stock_returns.columns
    n_dates = len(dates)
    stk = stock_returns.values

    result_arr = np.full((n_dates, len(stocks)), np.nan)

    for i in range(min_obs_abs, n_dates):
        start = max(0, i - window)
        actual_window = i - start
        w_full = weights[-actual_window:]

        stk_slice = stk[start:i]
        valid = np.isfinite(stk_slice)
        obs_count = valid.sum(axis=0)
        enough = obs_count >= min_obs_abs

        if not enough.any():
            continue

        w_mat = np.where(valid, w_full[:, None], 0.0)
        w_sum = w_mat.sum(axis=0, keepdims=True)
        w_sum = np.where(w_sum > 1e-10, w_sum, 1.0)
        w_norm = w_mat / w_sum

        stk_filled = np.where(valid, stk_slice, 0.0)
        mean = (w_norm * stk_filled).sum(axis=0)
        var = (w_norm * (stk_filled - mean[None, :]) ** 2).sum(axis=0)
        result_arr[i, enough] = np.sqrt(var[enough])

    return pd.DataFrame(result_arr, index=dates, columns=stocks)


def calc_cmra(stock_returns: pd.DataFrame, min_months: int = 3) -> pd.DataFrame:
    """CMRA = 过去 12 月累计对数收益极差 📖附录p41, 动态月数.

    Z(T) = Σ ln(1+r), 每月 21 交易日; CMRA = max(Z(1..N)) - min(Z(1..N)).
    对齐 Barra 官方: IPO<12 月股票用可得月数 (至少 min_months 月) 计算.
    """
    log_ret_vals = np.log1p(stock_returns.values)
    dates = stock_returns.index
    stocks = stock_returns.columns
    n_months = CMRA_MONTHS
    dpn = DAYS_PER_MONTH
    total_days = n_months * dpn
    n_dates = len(dates)
    n_stocks = len(stocks)

    result_arr = np.full((n_dates, n_stocks), np.nan)

    # 最少 min_months 月 × 21 日
    min_start = min_months * dpn

    for i in range(min_start, n_dates):
        start = max(0, i - total_days)
        actual_days = i - start
        actual_months = actual_days // dpn
        if actual_months < min_months:
            continue
        use_days = actual_months * dpn
        block = log_ret_vals[i - use_days:i]
        # reshape → (actual_months, dpn, n_stocks)
        z_monthly = np.nansum(block.reshape(actual_months, dpn, n_stocks), axis=1)
        z_cum = np.cumsum(z_monthly, axis=0)
        result_arr[i] = z_cum.max(axis=0) - z_cum.min(axis=0)

    return pd.DataFrame(result_arr, index=dates, columns=stocks)


# ── 3. Liquidity ──────────────────────────────────────

def calc_stom(turnover: pd.DataFrame) -> pd.DataFrame:
    """STOM = ln(最近 21 日换手率之和) 📖附录p40, 动态最小天数.

    min_periods 从 14 (21*0.7) 放宽到 5, 支持 IPO 第 1 周就有 STOM 值.
    rolling 会自动对 IPO 前 NaN 不计入 sum.
    """
    turnover_dec = turnover / 100.0
    rolling_sum = turnover_dec.rolling(window=STOM_WINDOW, min_periods=5).sum()
    return np.log(rolling_sum.replace(0, np.nan))


def calc_stoq(stom: pd.DataFrame) -> pd.DataFrame:
    """STOQ = ln(1/3 · Σ exp(STOM_τ)), T=3 月 📖附录p40, 动态最小天数.

    min_periods 从 21 放宽到 5, 支持 IPO 后 1 周就有 STOQ 值.
    """
    exp_stom = np.exp(stom)
    avg = exp_stom.rolling(window=3 * DAYS_PER_MONTH, min_periods=5).mean()
    return np.log(avg.replace(0, np.nan))


def calc_stoa(stom: pd.DataFrame) -> pd.DataFrame:
    """STOA = ln(1/12 · Σ exp(STOM_τ)), T=12 月 📖附录p40, 动态最小天数.

    min_periods 从 126 (6 月) 放宽到 21 (1 月), 支持 IPO 后 1 月就有 STOA 值.
    """
    exp_stom = np.exp(stom)
    avg = exp_stom.rolling(window=12 * DAYS_PER_MONTH, min_periods=DAYS_PER_MONTH).mean()
    return np.log(avg.replace(0, np.nan))


def calc_atvr(turnover: pd.DataFrame, min_obs_abs: int = 20) -> pd.DataFrame:
    """ATVR = 加权日换手率之和 📖附录p40, 动态窗口.

    窗口 252 日, 半衰期 63 日; 历史不足则用可得长度.
    """
    window = ATVR_WINDOW
    halflife = ATVR_HALFLIFE
    weights = _exp_weights(window, halflife)
    turnover_vals = turnover.values / 100.0

    dates = turnover.index
    stocks = turnover.columns
    n_dates = len(dates)
    result_arr = np.full((n_dates, len(stocks)), np.nan)

    for i in range(min_obs_abs, n_dates):
        start = max(0, i - window)
        actual_window = i - start
        w = weights[-actual_window:]
        vals = turnover_vals[start:i]
        valid = np.isfinite(vals)
        obs_count = valid.sum(axis=0)
        enough = obs_count >= min_obs_abs
        res = np.nansum(vals * w[:, None], axis=0)
        result_arr[i] = np.where(enough, res, np.nan)

    return pd.DataFrame(result_arr, index=dates, columns=stocks)


# ── 4. Momentum ───────────────────────────────────────

def _calc_exp_weighted_logret(stock_returns: pd.DataFrame,
                               window: int, halflife: int,
                               min_obs_abs: int = 20) -> pd.DataFrame:
    """通用指数加权对数收益率 (向量化).

    动态窗口对齐 Barra 官方: 历史不足 window 天时用可得长度
    (≥ min_obs_abs 天), 权重从 weights 尾部取.
    """
    weights = _exp_weights(window, halflife)
    log_ret_vals = np.log1p(stock_returns.values)
    n_dates = len(stock_returns)
    result_arr = np.full_like(log_ret_vals, np.nan)

    for i in range(min_obs_abs, n_dates):
        start = max(0, i - window)
        actual_window = i - start
        w = weights[-actual_window:]
        vals = log_ret_vals[start:i]
        # 逐股票: 要求 actual_window 内至少 min_obs_abs 天有值 (否则 NaN)
        valid = np.isfinite(vals)
        obs_count = valid.sum(axis=0)
        enough = obs_count >= min_obs_abs
        # 对 enough 股票: nansum 跳过 NaN
        res = np.nansum(vals * w[:, None], axis=0)
        res = np.where(enough, res, np.nan)
        result_arr[i] = res

    return pd.DataFrame(result_arr, index=stock_returns.index,
                        columns=stock_returns.columns)


def calc_rstr(stock_returns: pd.DataFrame) -> pd.DataFrame:
    """RSTR = 加权对数收益率 📖附录p40

    窗口252日, 半衰期126日, 滞后11日, 11日窗口等权平均。
    """
    raw = _calc_exp_weighted_logret(stock_returns, RSTR_WINDOW, RSTR_HALFLIFE)
    return _lag_and_avg(raw, RSTR_LAG, RSTR_AVG_WINDOW)


# ── 5. Short-Term Reversal ────────────────────────────

def calc_strev(stock_returns: pd.DataFrame) -> pd.DataFrame:
    """STREV = 加权对数收益率 📖附录p41

    窗口63日, 半衰期10日, 滞后1日, 3日窗口等权平均。
    """
    raw = _calc_exp_weighted_logret(stock_returns, STREV_WINDOW, STREV_HALFLIFE)
    return _lag_and_avg(raw, STREV_LAG, STREV_AVG_WINDOW)


# ── 6. Industry Momentum ─────────────────────────────

def calc_indmom(
    stock_returns: pd.DataFrame,
    circ_mv: pd.DataFrame,
    industry_map_fn,  # callable(date) -> {ts_code: industry}
) -> pd.DataFrame:
    """INDMOM 📖附录p39

    (1) RS_s: 个股加权对数收益率 (窗口6月, 半衰期1月)
    (2) RS_I: 行业加权平均 (c_i = sqrt(circ_mv) 归一化)
    (3) INDMOM = RS_I - c_s * RS_s
    滞后3日, 3日窗口等权平均。
    向量化: RS_s 用矩阵计算, RS_I 用 pandas groupby。
    """
    # RS_s: 个股加权对数收益率 (向量化)
    rs_panel = _calc_exp_weighted_logret(stock_returns, INDMOM_WINDOW, INDMOM_HALFLIFE)

    dates = stock_returns.index
    stocks = stock_returns.columns.tolist()
    n_dates = len(dates)
    raw_arr = np.full((n_dates, len(stocks)), np.nan)

    # 按月末缓存行业映射
    month_ends = pd.Series(dates).groupby(pd.Series(dates).dt.to_period("M")).last()
    ind_cache = {}
    for me_date in month_ends:
        ind_cache[me_date] = industry_map_fn(me_date)

    def _get_ind_map(date):
        # 找 <= date 的最近月末
        candidates = [d for d in month_ends if d <= date]
        return ind_cache[candidates[-1]] if candidates else {}

    # _calc_exp_weighted_logret 已经动态了, 从 min_obs_abs=20 开始有值;
    # INDMOM 每日依赖 rs_panel.values[i], NaN 行会自然被 valid 过滤
    for i in range(20, n_dates):
        date = dates[i]
        ind_map = _get_ind_map(date)
        if not ind_map:
            continue

        rs_vals = rs_panel.values[i]  # (n_stocks,)
        mv_row = circ_mv.values[i] if i < len(circ_mv) else np.full(len(stocks), np.nan)

        # 构建行业向量
        ind_codes = np.array([ind_map.get(s, "") for s in stocks])
        valid = (np.isfinite(rs_vals) & np.isfinite(mv_row) &
                 (mv_row > 0) & (ind_codes != ""))

        if valid.sum() < 10:
            continue

        sqrt_mv = np.sqrt(np.where(valid, mv_row, 0.0))
        rs_v = np.where(valid, rs_vals, 0.0)

        # 按行业分组: 用 pandas groupby 向量化
        ind_s = pd.Series(ind_codes[valid], index=np.where(valid)[0])
        sqrt_mv_s = pd.Series(sqrt_mv[valid], index=np.where(valid)[0])
        rs_s = pd.Series(rs_v[valid], index=np.where(valid)[0])

        # 行业内 sqrt_mv 总和
        group_total = sqrt_mv_s.groupby(ind_s).transform("sum")
        c_weights = sqrt_mv_s / group_total  # 归一化权重

        # RS_I = Σ c_i * RS_i (行业加权平均)
        weighted_rs = c_weights * rs_s
        rs_industry = weighted_rs.groupby(ind_s).transform("sum")

        # INDMOM = RS_I - c_s * RS_s
        indmom_vals = rs_industry - c_weights * rs_s

        valid_idx = np.where(valid)[0]
        raw_arr[i, valid_idx] = indmom_vals.values

    raw = pd.DataFrame(raw_arr, index=dates, columns=stocks)
    return _lag_and_avg(raw, INDMOM_LAG, INDMOM_AVG_WINDOW)


# ── 7. Seasonality ────────────────────────────────────

def calc_season(stock_returns: pd.DataFrame) -> pd.DataFrame:
    """SEASON = 过去5年已实现次月收益率的平均值 📖附录p41"""
    dates = stock_returns.index
    stocks = stock_returns.columns
    result = pd.DataFrame(np.nan, index=dates, columns=stocks)

    # 按月计算前向月收益率
    monthly_dates = stock_returns.resample("ME").last().index

    for i, date in enumerate(dates):
        month = date.month
        year = date.year
        # 过去 SEASON_YEARS 年的同月收益
        same_month_rets = []
        for y_offset in range(1, SEASON_YEARS + 1):
            target_year = year - y_offset
            # 找目标年月的收益率
            target_month_mask = (dates.year == target_year) & (dates.month == month)
            if target_month_mask.sum() == 0:
                continue
            month_rets = stock_returns.loc[target_month_mask].sum()  # 月收益近似
            same_month_rets.append(month_rets)

        if len(same_month_rets) >= 2:
            result.iloc[i] = pd.concat(same_month_rets, axis=1).mean(axis=1)

    return result


# ── 8. Long-Term Reversal ─────────────────────────────

def calc_ltrstr(stock_returns: pd.DataFrame) -> pd.DataFrame:
    """LTRSTR = -加权对数收益率 📖附录p40

    窗口1040日, 半衰期260日, 滞后273日, 11日等权平均, 取反。
    """
    raw = _calc_exp_weighted_logret(stock_returns, LTRSTR_WINDOW, LTRSTR_HALFLIFE)
    lagged = _lag_and_avg(raw, LTRSTR_LAG, LTRSTR_AVG_WINDOW)
    return -lagged  # 取反


def calc_lthalpha(
    stock_returns: pd.DataFrame,
    market_returns: pd.Series,
    min_obs_abs: int = 20,
) -> pd.DataFrame:
    """LTHALPHA = -长窗口 CAPM 截距 📖附录p40, 动态窗口.

    窗口 1040 日, 半衰期 260 日; 滞后 273 日, 11 日等权平均, 取反.
    """
    window = LTRSTR_WINDOW
    halflife = LTRSTR_HALFLIFE
    weights = _exp_weights(window, halflife)

    dates = stock_returns.index
    stocks = stock_returns.columns
    n_dates = len(dates)
    n_stocks = len(stocks)
    mkt = market_returns.reindex(dates).values
    stk = stock_returns.values

    raw_arr = np.full((n_dates, n_stocks), np.nan)

    for i in range(min_obs_abs, n_dates):
        start = max(0, i - window)
        actual_window = i - start
        w_full = weights[-actual_window:]

        mkt_slice = mkt[start:i]
        valid_mkt = np.isfinite(mkt_slice)
        if valid_mkt.sum() < min_obs_abs:
            continue

        w = w_full.copy()
        w[~valid_mkt] = 0
        if w.sum() < 1e-10:
            continue
        w_norm = w / w.sum()
        mkt_w = np.where(valid_mkt, mkt_slice, 0.0)
        mkt_mean = w_norm @ mkt_w
        mkt_demean = mkt_w - mkt_mean
        var_mkt = w_norm @ (mkt_demean ** 2)
        if var_mkt < 1e-16:
            continue

        stk_slice = stk[start:i]
        valid_both = np.isfinite(stk_slice) & valid_mkt[:, None]
        obs_count = valid_both.sum(axis=0)
        enough = obs_count >= min_obs_abs
        if not enough.any():
            continue

        w_mat = np.where(valid_both, w_full[:, None], 0.0)
        w_mat_sum = w_mat.sum(axis=0, keepdims=True)
        w_mat_sum = np.where(w_mat_sum > 1e-10, w_mat_sum, 1.0)
        w_mat_norm = w_mat / w_mat_sum

        stk_filled = np.where(valid_both, stk_slice, 0.0)
        stk_mean = (w_mat_norm * stk_filled).sum(axis=0)
        cov_sm = (w_mat_norm * (stk_filled - stk_mean[None, :]) * mkt_demean[:, None]).sum(axis=0)
        beta_vec = cov_sm / var_mkt
        alpha_vec = stk_mean - beta_vec * mkt_mean

        raw_arr[i, enough] = alpha_vec[enough]

    raw = pd.DataFrame(raw_arr, index=dates, columns=stocks)
    lagged = _lag_and_avg(raw, LTRSTR_LAG, LTRSTR_AVG_WINDOW)
    return -lagged


# ── 9. Book-to-Price ──────────────────────────────────

def calc_btop(book_value: pd.DataFrame, total_mv: pd.DataFrame) -> pd.DataFrame:
    """BTOP = 最近报告期普通股账面价值 / 当前总市值 📖附录p39"""
    return book_value / total_mv.replace(0, np.nan)


# ── 10. Earnings Yield ────────────────────────────────

def calc_etop(net_profit_ttm: pd.DataFrame, total_mv: pd.DataFrame) -> pd.DataFrame:
    """ETOP = TTM净利润 / 当前总市值 📖附录p39"""
    return net_profit_ttm / total_mv.replace(0, np.nan)


def calc_cetop(ocf_ttm: pd.DataFrame, total_mv: pd.DataFrame) -> pd.DataFrame:
    """CETOP = TTM经营现金流 / 当前总市值 📖附录p39"""
    return ocf_ttm / total_mv.replace(0, np.nan)


def calc_em(ebit_lfy: pd.DataFrame, total_mv: pd.DataFrame,
            ld_lfy: pd.DataFrame, cash_lfy: pd.DataFrame) -> pd.DataFrame:
    """EM = EBIT / EV 📖附录p39

    EBIT = 营业利润 + 财务费用 (上一财年)
    EV = 总市值 + 长期负债 - 现金 (A股无优先股)
    """
    ev = total_mv + ld_lfy.reindex_like(total_mv).fillna(0) - cash_lfy.reindex_like(total_mv).fillna(0)
    return ebit_lfy.reindex_like(total_mv) / ev.replace(0, np.nan)


# ── 11. Dividend Yield ────────────────────────────────

def calc_dtop(dps_lfy: pd.DataFrame, price_month_end: pd.DataFrame) -> pd.DataFrame:
    """DTOP = 上一财年每股股息 / 上月末股价 📖附录p39"""
    return dps_lfy / price_month_end.replace(0, np.nan)


# ── 12. Earnings Quality ──────────────────────────────

def calc_abs(noa_t: pd.DataFrame, noa_t1: pd.DataFrame,
             da: pd.DataFrame, ta: pd.DataFrame) -> pd.DataFrame:
    """ABS = -ACCR_BS / TA 📖附录p39

    ACCR_BS = NOA_t - NOA_{t-1} - DA
    NOA = (TA - Cash) - (TL - TD), TD = 带息债务
    """
    accr_bs = noa_t - noa_t1 - da
    return -accr_bs / ta.replace(0, np.nan)


def calc_acf(net_profit: pd.DataFrame, ocf: pd.DataFrame,
             cfi: pd.DataFrame, da: pd.DataFrame,
             ta: pd.DataFrame) -> pd.DataFrame:
    """ACF = -ACCR_CF / TA 📖附录p39

    ACCR_CF = NI - (CFO + CFI) + DA
    """
    accr_cf = net_profit - (ocf + cfi) + da
    return -accr_cf / ta.replace(0, np.nan)


# ── 13. Earnings Variability ──────────────────────────

def calc_variability(yearly_values: list[pd.DataFrame]) -> pd.DataFrame:
    """通用变异系数: std / |mean| 📖附录p39

    yearly_values: 过去5个财年的年度值 list，每个 (date × stock)
    """
    stacked = np.stack([v.astype(np.float64).values for v in yearly_values], axis=0)  # (5, dates, stocks)
    with np.errstate(divide="ignore", invalid="ignore"):
        std = _safe_nanstd(stacked, axis=0, ddof=1)
        mean = _safe_nanmean(stacked, axis=0)
        result = std / np.abs(mean)
    result = np.where(np.isfinite(result), result, np.nan)
    return pd.DataFrame(result, index=yearly_values[0].index,
                        columns=yearly_values[0].columns)


# ── 14. Growth ────────────────────────────────────────

def calc_growth_slope(yearly_values: list[pd.DataFrame], min_years: int = 2) -> pd.DataFrame:
    """通用增长率: N 年 OLS 斜率 / 平均值 📖附录p39

    对齐 Barra 官方动态窗口: n_years=5 是最大窗口, 允许 IPO<5 年股票用可得年数
    (至少 min_years 年) 计算, 不再一刀切返回 NaN.

    Bug 修复: 原代码 t_var 用全 5 年固定方差 (10), 但 slope_num 只对 non-NaN 年份累积,
    导致 n<5 股票的 slope 被系统性低估. 现在 t_mean/t_var 按每只股票每日的有效年份
    mask 动态计算, 与 slope_num 对齐.

    yearly_values: 过去 n_years 个财年的值, 从远到近排列.
    """
    n_years = len(yearly_values)
    stacked = np.stack([v.astype(np.float64).values for v in yearly_values], axis=0)  # (T, N_dates, N_stocks)
    T = stacked.shape[0]
    t = np.arange(1, T + 1, dtype=np.float64)

    # 按股票/日期的 NaN mask 计算有效年数
    valid = np.isfinite(stacked)                    # (T, N_dates, N_stocks)
    cnt = valid.sum(axis=0).astype(np.float64)      # (N_dates, N_stocks)

    # t_mean / t_var 按有效位置动态算 (替代原来固定的 t_mean=3, t_var=10)
    t_expand = np.broadcast_to(t[:, None, None], stacked.shape)
    t_masked = np.where(valid, t_expand, 0.0)
    cnt_safe = np.where(cnt > 0, cnt, 1.0)
    t_mean = t_masked.sum(axis=0) / cnt_safe        # (N_dates, N_stocks)
    t_demean = t_expand - t_mean[None, :, :]
    t_var = np.where(valid, t_demean ** 2, 0.0).sum(axis=0)   # (N_dates, N_stocks)

    # y_mean 同步按 mask 算
    y_masked = np.where(valid, stacked, 0.0)
    y_mean = y_masked.sum(axis=0) / cnt_safe
    y_demean = stacked - y_mean[None, :, :]

    slope_num = np.where(valid, t_demean * y_demean, 0.0).sum(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        slope = np.where(t_var > 1e-10, slope_num / t_var, np.nan)
        result = np.where(np.abs(y_mean) > 1e-10, slope / np.abs(y_mean), np.nan)

    # 强制最小年数门槛 (默认 2 年, IPO 后第一个年报出来就算)
    result = np.where(cnt >= min_years, result, np.nan)
    result = np.where(np.isfinite(result), result, np.nan)
    return pd.DataFrame(result, index=yearly_values[0].index,
                        columns=yearly_values[0].columns)


# ── 15. Leverage ──────────────────────────────────────

def calc_mlev(total_mv: pd.DataFrame, ld_lfy: pd.DataFrame) -> pd.DataFrame:
    """MLEV = (ME + LD) / ME 📖附录p40 (A股PE=0)"""
    me = total_mv
    ld = ld_lfy.reindex_like(me).fillna(0)
    return (me + ld) / me.replace(0, np.nan)


def calc_blev(be_lfy: pd.DataFrame, ld_lfy: pd.DataFrame) -> pd.DataFrame:
    """BLEV = (BE + LD) / BE 📖附录p40 (A股PE=0)"""
    return (be_lfy + ld_lfy) / be_lfy.replace(0, np.nan)


def calc_dtoa(tl_lfy: pd.DataFrame, ta_lfy: pd.DataFrame) -> pd.DataFrame:
    """DTOA = TL / TA 📖附录p40"""
    return tl_lfy / ta_lfy.replace(0, np.nan)


# ── 16. Profitability ─────────────────────────────────

def calc_ato(sales_ttm: pd.DataFrame, ta_latest: pd.DataFrame) -> pd.DataFrame:
    """ATO = Sales(TTM) / TA(最近报告期) 📖附录p40"""
    return sales_ttm / ta_latest.replace(0, np.nan)


def calc_gp(sales_lfy: pd.DataFrame, cogs_lfy: pd.DataFrame,
            ta_lfy: pd.DataFrame) -> pd.DataFrame:
    """GP = (Sales - COGS) / TA, 均为上一财年 📖附录p40"""
    return (sales_lfy - cogs_lfy) / ta_lfy.replace(0, np.nan)


def calc_gpm(sales_lfy: pd.DataFrame, cogs_lfy: pd.DataFrame) -> pd.DataFrame:
    """GPM = (Sales - COGS) / Sales, 均为上一财年 📖附录p41"""
    return (sales_lfy - cogs_lfy) / sales_lfy.replace(0, np.nan)


def calc_roa(earnings_ttm: pd.DataFrame, ta_latest: pd.DataFrame) -> pd.DataFrame:
    """ROA = Earnings(TTM) / TA(最近报告期) 📖附录p41"""
    return earnings_ttm / ta_latest.replace(0, np.nan)


# ── 17. Investment Quality ────────────────────────────

def calc_investment_quality_slope(yearly_values: list[pd.DataFrame]) -> pd.DataFrame:
    """AGRO/IGRO/CXGRO = -(5年OLS斜率 / 平均值) 📖附录p39-40

    取反: 增长越快，投资质量越差。
    """
    return -calc_growth_slope(yearly_values)


# ── 18. 分析师预期因子 (Wind 一致预期) ─────────────────

def calc_etopf(eps_fy1: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """ETOPF = 分析师预测 EP 比 = EPS(FY1) / 当前股价 📖上篇p6"""
    return eps_fy1 / close.replace(0, np.nan)


def calc_dtopf(dps_fy1: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """DTOPF = 分析师预测股息率 = DPS(FY1) / 当前股价 📖上篇p6"""
    return dps_fy1 / close.replace(0, np.nan)


def calc_egrlf(eps_fy1: pd.DataFrame, eps_fy2: pd.DataFrame) -> pd.DataFrame:
    """EGRLF = 分析师预测长期盈利增长率 📖上篇p7

    用 (EPS_FY2 - EPS_FY1) / |EPS_FY1| 近似长期增长率。
    """
    return (eps_fy2 - eps_fy1) / eps_fy1.abs().replace(0, np.nan)


def calc_etopf_std(eps_std_fy1: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """ETOPF_STD = 分析师预测 EP 标准差 = EPS_std(FY1) / 当前股价 📖上篇p6"""
    return eps_std_fy1 / close.replace(0, np.nan)


# ── 19. Analyst Sentiment (Trading Model) 📖附录p39 ──

def calc_rr(
    upgrade: pd.DataFrame,
    downgrade: pd.DataFrame,
    maintain: pd.DataFrame,
) -> pd.DataFrame:
    """RR = 评级调整比率 📖附录p39

    月度调整比率: (upgrade - downgrade) / (upgrade + downgrade + maintain)
    然后 3 个月等权平均。
    """
    total = upgrade + downgrade + maintain
    monthly_ratio = (upgrade - downgrade) / total.replace(0, np.nan)
    # 3个月(~63交易日)等权平均
    window = RR_MONTHS * DAYS_PER_MONTH
    return monthly_ratio.rolling(window=window, min_periods=max(1, window // 3)).mean()


def calc_etopf_c(eps_fy1: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """ETOPF_C = 分析师预测EP比的月度相对变化 📖附录p39

    月度变化: (EP_t - EP_{t-21}) / |EP_{t-21}|
    然后 4 个月等权平均。
    """
    ep = eps_fy1 / close.replace(0, np.nan)
    ep_lag = ep.shift(DAYS_PER_MONTH)  # 21 交易日前
    change = (ep - ep_lag) / ep_lag.abs().replace(0, np.nan)
    # 4个月(~84交易日)等权平均
    window = ETOPF_C_MONTHS * DAYS_PER_MONTH
    return change.rolling(window=window, min_periods=max(1, window // 3)).mean()


def calc_epsf_c(eps_fy1: pd.DataFrame) -> pd.DataFrame:
    """EPSF_C = 分析师预测EPS的月度相对变化 📖附录p39

    月度变化: (EPS_t - EPS_{t-21}) / |EPS_{t-21}|
    然后 4 个月等权平均。
    """
    eps_lag = eps_fy1.shift(DAYS_PER_MONTH)  # 21 交易日前
    change = (eps_fy1 - eps_lag) / eps_lag.abs().replace(0, np.nan)
    # 4个月(~84交易日)等权平均
    window = EPSF_C_MONTHS * DAYS_PER_MONTH
    return change.rolling(window=window, min_periods=max(1, window // 3)).mean()
