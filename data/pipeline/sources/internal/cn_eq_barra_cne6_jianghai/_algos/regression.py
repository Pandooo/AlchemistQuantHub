"""
Barra CNE6 WLS 回归求解。

带约束加权最小二乘法: 📖上篇p14-16
  min  (R - X·f)' W (R - X·f)
  s.t. Σ s_I · f_I = 0  (行业因子收益市值加权和为零)

解析解: f = C (C' X' W X C)^{-1} C' X' W R
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def build_exposure_matrix(
    style_factors: dict[str, pd.DataFrame],
    industry_map: dict[str, str],  # {ts_code: industry}
    date: pd.Timestamp,
    stocks: list[str],
) -> tuple[np.ndarray, list[str], list[str]]:
    """
    构建因子暴露矩阵 X (N × K)。

    列顺序: [国家因子(1)] + [行业因子(P)] + [风格因子(Q)]
    K = 1 + P + Q

    Returns:
        X: (N, K) 暴露矩阵
        factor_names: K 个因子名称
        valid_stocks: 实际参与的股票列表
    """
    # 行业因子: one-hot
    all_industries = sorted(set(industry_map.values()))
    ind_to_idx = {name: i for i, name in enumerate(all_industries)}
    n_industries = len(all_industries)

    # 风格因子名称
    style_names = sorted(style_factors.keys())
    n_styles = len(style_names)

    K = 1 + n_industries + n_styles
    factor_names = (["Country"] +
                    [f"Ind_{name}" for name in all_industries] +
                    style_names)

    N = len(stocks)
    X = np.full((N, K), np.nan)

    # 国家因子: 所有股票暴露 = 1
    X[:, 0] = 1.0

    # 行业因子: one-hot (向量化)
    ind_codes = np.array([ind_to_idx.get(industry_map.get(s), -1) for s in stocks])
    valid_ind = ind_codes >= 0
    if valid_ind.any():
        X[valid_ind, 1:1 + n_industries] = 0.0
        rows = np.where(valid_ind)[0]
        cols = 1 + ind_codes[valid_ind]
        X[rows, cols] = 1.0

    # 风格因子 (向量化)
    # 📖 M2 修复: 所有 style 因子统一 fillna(0) —— 预处理后 0 = 市值加权均值 = 无暴露.
    # 此前仅对 Analyst Sentiment 填 0, 其他因子 NaN 导致整行股票被 WLS 剔除,
    # 造成每日有效样本数跨因子不一致. 统一填 0 等价于"对无暴露股票不做 style 惩罚".
    for j, sname in enumerate(style_names):
        sf = style_factors[sname]
        if date in sf.index:
            vals = sf.loc[date].reindex(stocks).values
            vals = np.where(np.isfinite(vals), vals, 0.0)
            X[:, 1 + n_industries + j] = vals

    return X, factor_names, all_industries


def build_constraint_matrix(
    n_industries: int,
    n_styles: int,
    industry_weights: np.ndarray,
) -> np.ndarray:
    """
    构建约束矩阵 C (K × K-1) 📖上篇p15。

    约束: Σ s_I · f_I = 0
    将最后一个行业因子表示为其他行业因子的加权线性组合。

    C 的结构:
        第1行(国家因子):  [1, 0, ..., 0]
        行业因子行(1..P-1): 单位矩阵
        行业因子行(P):     [-s_1/s_P, ..., -s_{P-1}/s_P]
        风格因子行:        单位矩阵
    """
    K = 1 + n_industries + n_styles
    K_minus_1 = K - 1

    C = np.zeros((K, K_minus_1))

    # 国家因子
    C[0, 0] = 1.0

    # 行业因子 (前 P-1 个)
    for i in range(n_industries - 1):
        C[1 + i, 1 + i] = 1.0

    # 最后一个行业因子: 用约束表达
    s_P = industry_weights[-1]
    if abs(s_P) < 1e-15:
        s_P = 1e-15
    for i in range(n_industries - 1):
        C[1 + n_industries - 1, 1 + i] = -industry_weights[i] / s_P

    # 风格因子
    for j in range(n_styles):
        C[1 + n_industries + j, n_industries + j] = 1.0

    return C


def wls_regression(
    returns: np.ndarray,       # (N,) 当日股票收益率
    X: np.ndarray,             # (N, K) 因子暴露矩阵
    weights: np.ndarray,       # (N,) sqrt(自由流通市值)
    industry_weights: np.ndarray,  # (P,) 各行业自由流通市值占比
    n_industries: int,
    n_styles: int,
) -> tuple[np.ndarray, np.ndarray, float]:
    """
    带约束 WLS 回归 📖上篇p14-16。

    Returns:
        factor_returns: (K,) 因子收益率
        residuals: (N,) 特异收益
        r2_uc: 非中心化 R²_UC
    """
    # 有效样本
    valid = (np.isfinite(returns) & np.all(np.isfinite(X), axis=1) &
             np.isfinite(weights) & (weights > 0))
    if valid.sum() < X.shape[1] + 10:
        return np.full(X.shape[1], np.nan), np.full(len(returns), np.nan), np.nan

    R = returns[valid]
    Xv = X[valid]
    w = weights[valid]

    # 归一化权重 📖上篇p10: w_i = sqrt(s_i) / Σ sqrt(s_j)
    w_norm = w / w.sum()

    # 权重矩阵 W = diag(w_norm)
    W_sqrt = np.sqrt(w_norm)

    # 构建约束矩阵
    C = build_constraint_matrix(n_industries, n_styles, industry_weights)

    # 加权: X_w = W^{1/2} X, R_w = W^{1/2} R
    Xw = Xv * W_sqrt[:, None]
    Rw = R * W_sqrt

    # 带约束解: f = C (C' X' W X C)^{-1} C' X' W R 📖上篇p15
    XwC = Xw @ C  # (N, K-1)
    try:
        gram = XwC.T @ XwC
        rhs = XwC.T @ Rw
        f_reduced = np.linalg.solve(gram, rhs)
    except np.linalg.LinAlgError:
        return np.full(X.shape[1], np.nan), np.full(len(returns), np.nan), np.nan

    # 还原完整因子收益
    factor_returns_full = C @ f_reduced

    # 残差
    residuals_full = np.full(len(returns), np.nan)
    predicted = Xv @ factor_returns_full
    residuals_full[valid] = R - predicted

    # R²_UC (非中心化) 📖上篇p11
    ss_res = np.sum(w_norm * (R - predicted) ** 2)
    ss_tot = np.sum(w_norm * R ** 2)
    r2_uc = 1.0 - ss_res / ss_tot if ss_tot > 1e-16 else np.nan

    return factor_returns_full, residuals_full, r2_uc


def run_daily_regression(
    stock_returns: pd.DataFrame,    # (date × stock) 日收益率
    style_factors: dict[str, pd.DataFrame],  # 风格因子暴露
    circ_mv: pd.DataFrame,          # 流通市值
    industry_map_fn,                 # callable(date) -> {ts_code: industry}
    universe_mask: pd.DataFrame,     # (date × stock) bool
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """
    逐日执行 WLS 回归。

    Returns:
        factor_returns_df: (date × factor) 因子收益率
        residuals_df: (date × stock) 特异收益
        r2_series: (date,) R²_UC
    """
    dates = stock_returns.index
    stocks = stock_returns.columns.tolist()

    # 📖 m-6 修复: SPEC §6 FV-3 要求 WLS 权重用 T-1 流通市值. 预先 shift 一天.
    circ_mv_lag1 = circ_mv.shift(1)

    # 每天的 factor_names 用 Series 存, 最后按并集对齐 (行业数可能按日变化: 2019 新增综合金融等)
    per_day_fr: list[pd.Series] = []
    all_residuals = []
    all_r2 = []
    all_dates = []

    for date in dates:
        # 获取行业映射
        ind_map = industry_map_fn(date)
        if not ind_map:
            continue

        # 获取有效股票
        mask = universe_mask.loc[date] if date in universe_mask.index else pd.Series(True, index=stocks)
        valid_stocks = [s for s in stocks if mask.get(s, False) and s in ind_map]
        if len(valid_stocks) < 100:
            continue

        # 构建暴露矩阵
        X, factor_names, all_industries = build_exposure_matrix(
            style_factors, ind_map, date, valid_stocks)

        # 收益率
        R = stock_returns.loc[date, valid_stocks].values.astype(np.float64)

        # 权重: sqrt(自由流通市值)
        mv = circ_mv_lag1.loc[date, valid_stocks].values.astype(np.float64) if date in circ_mv_lag1.index else np.full(len(valid_stocks), np.nan)
        w = np.sqrt(np.where(np.isfinite(mv) & (mv > 0), mv, 0))

        # 行业市值占比 (向量化)
        n_ind = len(all_industries)
        n_style = len(style_factors)
        ind_to_idx = {name: idx for idx, name in enumerate(all_industries)}
        ind_codes = np.array([ind_to_idx.get(ind_map.get(s), -1) for s in valid_stocks])
        valid_mv = np.isfinite(mv) & (mv > 0) & (ind_codes >= 0)
        ind_mv = np.zeros(n_ind)
        if valid_mv.any():
            np.add.at(ind_mv, ind_codes[valid_mv], mv[valid_mv])
        ind_mv_total = ind_mv.sum()
        industry_weights = ind_mv / ind_mv_total if ind_mv_total > 0 else np.ones(n_ind) / n_ind

        # 回归
        fr, resid, r2 = wls_regression(R, X, w, industry_weights, n_ind, n_style)

        per_day_fr.append(pd.Series(fr, index=factor_names, name=date))
        all_residuals.append(pd.Series(resid, index=valid_stocks))
        all_r2.append(r2)
        all_dates.append(date)

    if not all_dates:
        raise ValueError("No valid regression dates")

    # 按所有日期行业并集对齐 (缺失行业填 NaN, 例 2019 前"综合金融"列为 NaN)
    factor_returns_df = pd.DataFrame(per_day_fr)  # auto-aligns by Series.index
    factor_returns_df.index = all_dates
    residuals_df = pd.DataFrame(
        {d: r for d, r in zip(all_dates, all_residuals)}).T.reindex(
        columns=stocks)
    r2_series = pd.Series(all_r2, index=all_dates, name="R2_UC")

    return factor_returns_df, residuals_df, r2_series
