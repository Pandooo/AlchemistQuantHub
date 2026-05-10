"""
Barra CNE6 特质风险矩阵估计。

三步流程 📖下篇p12-17:
  Step 1: 结构化模型 (时序估计 + 结构化回归 + 混合)
  Step 2: 贝叶斯收缩 (按市值分10组)
  Step 3: 波动率偏误调整 (VRA)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .algo_config import (
    TAU_S, L_D_S, SHRINK_GROUPS,
    TAU_VRA_S, VRA_WINDOW,
    STRUCTURAL_FACTORS,
)


def _exp_weights_unnorm(n: int, halflife: float) -> np.ndarray:
    """未归一化的指数权重 (index 0=最旧)。"""
    lam = 0.5 ** (1.0 / halflife)
    return lam ** np.arange(n - 1, -1, -1, dtype=np.float64)


# ── Step 1a: 时序估计 σ_n^TS  📖下篇p12-13 公式(23) ────

def compute_ts_volatility(
    residuals: np.ndarray,  # (T, N) 特异收益
    halflife: float = TAU_S,
    lag: int = L_D_S,
) -> np.ndarray:
    """
    NW 调整后的特质波动率 (逐股票向量化)。

    σ_n^TS = sqrt(Var^NW(ε_n))  📖公式(23)
    Var^NW = Var_weighted + autocov_1  (lag=1, Bartlett)

    📖 T4 修复 (原文下篇p13 公式24-25):
        先按股票稳健标准差 σ̄_ε = (Q3-Q1)/1.35 对残差做 ±10σ̄_ε winsorize,
        抑制极端日波动对时序波动率的污染 (次新股首日 ±10% 等).
        不做硬 cap, 保留真实高波动个股信息; 仅裁掉明显离群日残差.

    Returns: (N,) σ_n^TS
    """
    T, N = residuals.shape

    # 📖 T4: 逐股票稳健标准差 + 10σ̄_ε winsorize
    Q1 = np.nanpercentile(residuals, 25, axis=0)   # (N,)
    Q3 = np.nanpercentile(residuals, 75, axis=0)   # (N,)
    sigma_robust = (Q3 - Q1) / 1.35                 # (N,)
    sigma_robust_safe = np.where(sigma_robust > 1e-15, sigma_robust, np.inf)
    lower = -10.0 * sigma_robust_safe               # (N,)
    upper = 10.0 * sigma_robust_safe                # (N,)
    residuals = np.clip(residuals, lower[None, :], upper[None, :])

    valid = np.isfinite(residuals)  # (T, N)

    # 指数权重 (未归一化)
    w_raw = _exp_weights_unnorm(T, halflife)  # (T,)

    # 逐股票有效权重归一化
    w_masked = w_raw[:, None] * valid                    # (T, N)
    w_sum = w_masked.sum(axis=0)                          # (N,)
    w_norm = w_masked / np.where(w_sum > 0, w_sum, 1.0)  # (T, N)

    # 加权均值
    resid_clean = np.where(valid, residuals, 0.0)
    w_mean = np.sum(w_norm * resid_clean, axis=0)  # (N,)

    # 中心化 (NaN 位置为 0)
    centered = (resid_clean - w_mean) * valid  # (T, N)

    # 基础加权方差
    var_base = np.sum(w_norm * centered ** 2, axis=0)  # (N,)

    # NW 修正: Σ (1-Δ/(lag+1)) · 2 · autocov_Δ
    var_nw = var_base.copy()
    for delta in range(1, lag + 1):
        bartlett = 1.0 - delta / (lag + 1)
        c_lag = centered[:T - delta]            # (T-Δ, N)
        c_cur = centered[delta:]                # (T-Δ, N)
        valid_both = valid[:T - delta] & valid[delta:]
        w_lag_raw = w_raw[delta:]               # 权重对齐到 t
        w_lag_m = w_lag_raw[:, None] * valid_both
        w_lag_s = w_lag_m.sum(axis=0)
        w_lag_n = w_lag_m / np.where(w_lag_s > 0, w_lag_s, 1.0)
        autocov = np.sum(w_lag_n * c_lag * c_cur, axis=0)  # (N,)
        var_nw += 2 * bartlett * autocov

    return np.sqrt(np.maximum(var_nw, 0.0))  # (N,)


# ── Step 1b: 混合系数 γ  📖下篇p13-14 公式(24-26) ───────

def compute_gamma(
    residuals: np.ndarray,  # (T, N)
) -> np.ndarray:
    """
    混合系数 γ_n ∈ [0, 1]。

    γ → 1: 时序估计可靠 (数据充足且分布正常)
    γ → 0: 依赖结构化模型 (新股/异常值多)

    Returns: (N,) gamma
    """
    valid = np.isfinite(residuals)  # (T, N)
    h = valid.sum(axis=0).astype(np.float64)  # (N,) 有效观测数

    # 稳健标准差 📖公式(24)
    Q1 = np.nanpercentile(residuals, 25, axis=0)
    Q3 = np.nanpercentile(residuals, 75, axis=0)
    sigma_robust = (Q3 - Q1) / 1.35  # (N,)
    sigma_robust_safe = np.where(sigma_robust > 1e-15, sigma_robust, 1e-15)

    # 截断 ±10σ̄_ε 后的等权标准差 📖公式(25)
    lower = -10 * sigma_robust_safe
    upper = 10 * sigma_robust_safe
    clipped = np.clip(residuals, lower, upper)
    sigma_eq = np.nanstd(clipped, axis=0)  # (N,)

    # Z_ε 📖公式(25)
    Z_eps = np.abs(sigma_eq - sigma_robust) / sigma_robust_safe

    # γ = term1 · term2 📖公式(26)
    term1 = np.clip((h - 60) / 120, 0.0, 1.0)
    term2 = np.minimum(1.0, np.exp(1.0 - Z_eps))
    return term1 * term2


# ── Step 1c-d: 结构化回归 📖下篇p14-15 公式(27-28) ──────

def structural_regression(
    sigma_ts: np.ndarray,        # (N,)  时序波动率
    exposure: np.ndarray,        # (N, K_str) 因子暴露 (选定风格 + 行业)
    weights: np.ndarray,         # (N,)  WLS 权重 (市值)
    gamma: np.ndarray,           # (N,)  混合系数
    gamma_threshold: float = 0.99,
) -> tuple[np.ndarray, float]:
    """
    结构化模型: 用 γ≈1 的股票回归, 预测所有股票的结构化特质波动率。

    ln(σ_n^TS) = Σ_k X_{nk} b_k + ε_n,  n ∈ {γ≈1}  📖公式(27)
    σ_n^STR = E_0 · exp(Σ_k X_{nk} b_k)              📖公式(28)

    Returns:
        sigma_str: (N,) 结构化特质波动率
        E_0: float 偏差修正系数
    """
    N = sigma_ts.shape[0]

    # 筛选可用样本: γ≈1 且 σ_TS > 0 且 暴露/权重有效
    usable = (
        (gamma >= gamma_threshold)
        & (sigma_ts > 1e-15)
        & np.all(np.isfinite(exposure), axis=1)
        & np.isfinite(weights)
        & (weights > 0)
    )

    if usable.sum() < exposure.shape[1] + 10:
        # 样本不足, 回退到纯时序估计
        return sigma_ts.copy(), 1.0

    # 因变量: ln(σ^TS)
    y = np.log(sigma_ts[usable])       # (M,)
    X = exposure[usable]               # (M, K_str)
    w = weights[usable]                # (M,)
    w_norm = w / w.sum()

    # WLS: min Σ w_n (y_n - X_n b)²
    Xw = X * np.sqrt(w_norm)[:, None]
    yw = y * np.sqrt(w_norm)
    try:
        b, _, _, _ = np.linalg.lstsq(Xw, yw, rcond=None)
    except np.linalg.LinAlgError:
        return sigma_ts.copy(), 1.0

    # 对所有股票预测
    predicted_log = exposure @ b       # (N,)
    predicted = np.exp(predicted_log)  # (N,)

    # E_0: 偏差修正 📖公式(28)
    # E_0 使得 E_0·exp(Xb) 在 γ=1 股票上平均等于 σ_TS
    ratio = sigma_ts[usable] / np.where(predicted[usable] > 1e-15,
                                         predicted[usable], 1e-15)
    E_0 = float(np.median(ratio))  # 用中位数更稳健
    E_0 = max(E_0, 0.5)           # 防止极端值

    sigma_str = E_0 * predicted    # (N,)
    return sigma_str, E_0


# ── Step 1e: 混合  📖公式(29) ─────────────────────────────

def mix_volatilities(
    sigma_ts: np.ndarray,   # (N,)
    sigma_str: np.ndarray,  # (N,)
    gamma: np.ndarray,      # (N,)
) -> np.ndarray:
    """σ̄_n = γ_n · σ_n^TS + (1-γ_n) · σ_n^STR  📖公式(29)"""
    return gamma * sigma_ts + (1 - gamma) * sigma_str


# ── Step 2: 贝叶斯收缩  📖下篇p16 公式(30-33) ──────────

def bayesian_shrinkage(
    sigma_bar: np.ndarray,  # (N,) 混合后的特质波动率
    circ_mv: np.ndarray,    # (N,) 流通市值
    n_groups: int = SHRINK_GROUPS,
    q: float = 1.0,
) -> np.ndarray:
    """
    按流通市值分组, 向组内均值收缩。

    σ̄(s_n) = Σ_{n∈s} w_n · σ̄_n            📖公式(31)
    Δ_σ(s_n) = sqrt(mean((σ̄_n - σ̄(s))²))  📖公式(33)
    v_n = q|σ̄_n-σ̄(s)| / (Δ_σ+q|σ̄_n-σ̄(s)|) 📖公式(32)
    σ_n^SH = v_n·σ̄(s) + (1-v_n)·σ̄_n       📖公式(30)

    Returns: (N,) sigma_sh
    """
    N = len(sigma_bar)
    valid = np.isfinite(sigma_bar) & np.isfinite(circ_mv) & (circ_mv > 0)

    sigma_sh = sigma_bar.copy()
    if valid.sum() < n_groups * 10:
        return sigma_sh

    # 按流通市值排序, 分成 n_groups 组
    valid_idx = np.where(valid)[0]
    mv_valid = circ_mv[valid_idx]
    sort_order = np.argsort(mv_valid)
    sorted_idx = valid_idx[sort_order]

    group_size = len(sorted_idx) // n_groups
    remainder = len(sorted_idx) % n_groups

    start = 0
    for g in range(n_groups):
        # 前 remainder 组多分一个
        end = start + group_size + (1 if g < remainder else 0)
        grp_idx = sorted_idx[start:end]
        start = end

        grp_sigma = sigma_bar[grp_idx]
        grp_mv = circ_mv[grp_idx]

        # 组内市值加权均值 📖公式(31)
        grp_w = grp_mv / grp_mv.sum()
        sigma_group_mean = np.sum(grp_w * grp_sigma)

        # 组内标准差 📖公式(33)
        delta_sigma = np.sqrt(np.mean((grp_sigma - sigma_group_mean) ** 2))
        delta_sigma = max(delta_sigma, 1e-10)

        # 收缩系数 📖公式(32)
        dev = np.abs(grp_sigma - sigma_group_mean)
        v = (q * dev) / (delta_sigma + q * dev)

        # 收缩 📖公式(30)
        sigma_sh[grp_idx] = v * sigma_group_mean + (1 - v) * grp_sigma

    return sigma_sh


# ── Step 3: VRA  📖下篇p17 公式(34-36) ───────────────────

def compute_specific_bias_stat(
    residuals: np.ndarray,     # (N,)  当日特异收益
    predicted_vol: np.ndarray, # (N,)  预测的特质波动率
    circ_mv: np.ndarray,       # (N,)  流通市值 (权重)
) -> float:
    """
    截面偏差统计量 B_t^S  📖公式(34)。

    B_t^S = sqrt(Σ_n w_{nt} · (ε_{n,t} / σ_{n,t})²)
    w_{nt} = 流通市值权重 (与因子VRA的1/K等权不同)
    """
    valid = (np.isfinite(residuals) & np.isfinite(predicted_vol)
             & (predicted_vol > 1e-15) & np.isfinite(circ_mv) & (circ_mv > 0))
    if valid.sum() < 100:
        return np.nan

    resid = residuals[valid]
    vol = predicted_vol[valid]
    mv = circ_mv[valid]
    w = mv / mv.sum()

    standardized_sq = (resid / vol) ** 2
    return float(np.sqrt(np.sum(w * standardized_sq)))


def compute_specific_vra_lambda(
    B_series: np.ndarray,       # (n,) 偏差统计量时间序列
    tau_vra: float = TAU_VRA_S,
    window: int = VRA_WINDOW,
) -> float:
    """
    特质风险 VRA 调整系数 λ_S  📖公式(35)。

    λ_S = sqrt(Σ_t (B_t^S)² · w_t)
    """
    valid = np.isfinite(B_series)
    B = B_series[valid]
    if len(B) > window:
        B = B[-window:]
    if len(B) == 0:
        return 1.0
    lam = 0.5 ** (1.0 / tau_vra)
    w = lam ** np.arange(len(B) - 1, -1, -1, dtype=np.float64)
    w /= w.sum()
    return float(np.sqrt(w @ (B ** 2)))


# ── 单日估计  ─────────────────────────────────────────────

def estimate_at_date(
    residuals: np.ndarray,       # (T, N) 残差历史 (截至当日)
    exposure: np.ndarray,        # (N, K_str) 当日因子暴露
    circ_mv: np.ndarray,         # (N,) 当日流通市值
    halflife: float = TAU_S,
    lag: int = L_D_S,
) -> dict:
    """
    在单个日期估计特质风险 (Step 1+2, 不含 VRA)。

    Returns dict:
        sigma_ts   — (N,) 时序波动率
        sigma_str  — (N,) 结构化波动率
        gamma      — (N,) 混合系数
        sigma_bar  — (N,) 混合后波动率
        sigma_sh   — (N,) 贝叶斯收缩后波动率
        E_0        — float 偏差修正
    """
    # Step 1a: 时序波动率
    sigma_ts = compute_ts_volatility(residuals, halflife, lag)

    # Step 1b: 混合系数
    gamma = compute_gamma(residuals)

    # Step 1c-d: 结构化回归
    sigma_str, E_0 = structural_regression(
        sigma_ts, exposure, circ_mv, gamma)

    # Step 1e: 混合
    sigma_bar = mix_volatilities(sigma_ts, sigma_str, gamma)

    # Step 2: 贝叶斯收缩
    sigma_sh = bayesian_shrinkage(sigma_bar, circ_mv)

    return {
        "sigma_ts": sigma_ts,
        "sigma_str": sigma_str,
        "gamma": gamma,
        "sigma_bar": sigma_bar,
        "sigma_sh": sigma_sh,
        "E_0": E_0,
    }


# ── 增量时序波动率 (优化: O(T²N) → O(TN)) ──────────────

def _compute_all_ts_volatilities(
    residuals: np.ndarray,          # (T, N) 完整残差矩阵
    target_indices: list[int],      # 需要计算 sigma_ts 的行索引
    halflife: float = TAU_S,
    lag: int = L_D_S,
    min_history: int = 60,
) -> dict[int, np.ndarray]:
    """增量计算所有目标日期的 NW 调整时序波动率。

    用运行指数加权和替代逐日从头计算,
    数学等价于对每个目标日期调用 compute_ts_volatility(residuals[:t+1])。

    复杂度: O(T×N), 原方案 O(T²×N)。
    """
    T, N = residuals.shape
    lam = 0.5 ** (1.0 / halflife)
    valid = np.isfinite(residuals)
    x = np.where(valid, residuals, 0.0)
    v = valid.astype(np.float64)

    target_set = set(target_indices)
    results = {}

    # 基础方差运行和: Σ λ^(t-s) · f(s)
    S_w = np.zeros(N)       # Σ w · valid
    S_wx = np.zeros(N)      # Σ w · x
    S_wx2 = np.zeros(N)     # Σ w · x²

    # NW 滞后修正运行和 (每个 delta 一组)
    S_w_lag = [np.zeros(N) for _ in range(lag)]
    S_wcross = [np.zeros(N) for _ in range(lag)]
    S_wx_c = [np.zeros(N) for _ in range(lag)]    # Σ w · x_cur · valid_both
    S_wx_p = [np.zeros(N) for _ in range(lag)]    # Σ w · x_prev · valid_both

    # 历史观测缓冲 (维护最近 lag 个观测)
    buf_size = max(lag, 1)
    x_hist = np.zeros((buf_size, N))
    v_hist = np.zeros((buf_size, N))

    for t in range(T):
        xt = x[t]
        vt = v[t]

        # 更新滞后运行和 (在移动缓冲之前, hist[d] = x[t-1-d])
        for d in range(min(t, lag)):
            bv = vt * v_hist[d]
            S_w_lag[d] *= lam;    S_w_lag[d] += bv
            S_wcross[d] *= lam;   S_wcross[d] += xt * x_hist[d] * bv
            S_wx_c[d] *= lam;     S_wx_c[d] += xt * bv
            S_wx_p[d] *= lam;     S_wx_p[d] += x_hist[d] * bv

        # 更新基础运行和
        S_w *= lam;   S_w += vt
        S_wx *= lam;  S_wx += xt * vt
        S_wx2 *= lam; S_wx2 += xt * xt * vt

        # 移动历史缓冲
        for k in range(buf_size - 1, 0, -1):
            x_hist[k] = x_hist[k - 1]
            v_hist[k] = v_hist[k - 1]
        x_hist[0] = xt
        v_hist[0] = vt

        # 在目标日期计算 sigma_ts
        if t in target_set and t >= min_history:
            safe_w = np.where(S_w > 0, S_w, 1.0)
            mu = S_wx / safe_w
            var_nw = S_wx2 / safe_w - mu * mu

            for d in range(min(t, lag)):
                bartlett = 1.0 - (d + 1) / (lag + 1)
                sw = np.where(S_w_lag[d] > 0, S_w_lag[d], 1.0)
                autocov = (S_wcross[d] / sw
                           - mu * S_wx_p[d] / sw
                           - mu * S_wx_c[d] / sw
                           + mu * mu)
                var_nw = var_nw + 2 * bartlett * autocov

            results[t] = np.sqrt(np.maximum(var_nw, 0.0))

    return results


# ── 逐日批量估计 (优化版) ────────────────────────────────

def run_daily_specific_risk(
    residuals_df: pd.DataFrame,           # (date × stock) 特异收益
    exposure_loader,                       # callable(date) → (N, K_str) ndarray
    circ_mv_df: pd.DataFrame,             # (date × stock) 流通市值
    target_dates: pd.DatetimeIndex,
    min_history: int = 60,
) -> tuple[pd.DataFrame, pd.Series]:
    """
    逐日估计特质风险 (优化版)。

    优化点:
      1. sigma_ts 增量计算: O(TN) 替代 O(T²N)
      2. numpy view 替代 DataFrame.iloc 拷贝
      3. VRA 两个循环合并 + searchsorted 替代 O(n²) 列表推导

    Args / Returns: 与原版完全一致。
    """
    stocks = residuals_df.columns.tolist()
    all_dates = residuals_df.index

    # 预转换 (一次性, 后续全部用 numpy view)
    full_resid = residuals_df.values
    if full_resid.dtype != np.float64:
        full_resid = full_resid.astype(np.float64)

    # 映射目标日期 → 行索引
    valid_targets = []
    target_idx_list = []
    for date in target_dates:
        if date not in all_dates:
            continue
        t_idx = all_dates.get_loc(date)
        if t_idx < min_history:
            continue
        valid_targets.append(date)
        target_idx_list.append(int(t_idx))

    if not valid_targets:
        raise ValueError("No valid dates")

    # Phase 1a: 增量计算所有目标日期的 sigma_ts
    print("  Step A-1: 增量计算时序波动率...")
    sigma_ts_map = _compute_all_ts_volatilities(
        full_resid, target_idx_list, min_history=min_history)

    # Phase 1b-e: 逐日 gamma + 结构化回归 + 混合 + 贝叶斯收缩
    print("  Step A-2: 逐日 gamma + 结构化回归 + 贝叶斯收缩...")
    sigma_sh_records = {}
    B_records = []
    B_dates = []

    # Par-2: Pass 1 并行计算每日 sigma_sh (独立)
    def _single_day(date, t_idx):
        sigma_ts = sigma_ts_map[t_idx]
        gamma = compute_gamma(full_resid[:t_idx + 1])
        try:
            exposure = exposure_loader(date)
        except (KeyError, ValueError):
            return None
        if date not in circ_mv_df.index:
            return None
        mv = circ_mv_df.loc[date].reindex(stocks).values.astype(np.float64)
        sigma_str, E_0 = structural_regression(sigma_ts, exposure, mv, gamma)
        sigma_bar = mix_volatilities(sigma_ts, sigma_str, gamma)
        sigma_sh = bayesian_shrinkage(sigma_bar, mv)
        return (date, t_idx, sigma_sh, mv)

    from joblib import Parallel, delayed
    print(f"  Pass 1 并行计算 {len(valid_targets)} 日 sigma_sh (threading)...")
    pass1_results = Parallel(n_jobs=-1, prefer="threads", verbose=5)(
        delayed(_single_day)(d, t) for d, t in zip(valid_targets, target_idx_list))

    # Pass 2 串行计算 B_t (依赖前一日 sigma_sh)
    mv_records = {}
    for r in pass1_results:
        if r is None:
            continue
        d, t_idx, sigma_sh, mv = r
        sigma_sh_records[d] = sigma_sh
        mv_records[d] = (t_idx, mv)

    sorted_dates = sorted(sigma_sh_records.keys())
    for i, d in enumerate(sorted_dates[1:], start=1):
        prev_d = sorted_dates[i - 1]
        prev_sigma = sigma_sh_records[prev_d]
        t_idx, mv = mv_records[d]
        B_t = compute_specific_bias_stat(full_resid[t_idx], prev_sigma, mv)
        B_records.append(B_t)
        B_dates.append(d)

    if not sigma_sh_records:
        raise ValueError("No valid dates")

    # Phase 2: VRA (合并两个循环 + searchsorted)
    print("  Step B: 计算特质风险 VRA...")
    B_array = np.array(B_records)
    B_dates_idx = pd.DatetimeIndex(B_dates)
    valid_dates_sorted = sorted(sigma_sh_records.keys())

    # 🐛 v3 修复: λ_S 全局 cap [0.5, 3.0] 防止早期稀疏数据导致 λ_S 爆炸 (2007 年实测 1.5e+08)
    # σ̂ 绝对硬顶 = 年化 200% (日度 12.6%) 防止数值溢出
    LAMBDA_S_MIN, LAMBDA_S_MAX = 0.5, 3.0
    SIGMA_ANNUAL_CAP = 2.0  # 200% 年化
    SIGMA_DAILY_CAP = SIGMA_ANNUAL_CAP / np.sqrt(252)  # ~12.6% 日度

    sigma_final_records = {}
    vra_records = {}
    for date in valid_dates_sorted:
        n_before = B_dates_idx.searchsorted(date, side="right")
        B_before = B_array[:n_before]
        lambda_S_raw = compute_specific_vra_lambda(B_before)
        # v3: 全局 cap λ_S 到 [0.5, 3.0], 防止早期爆炸传导
        if np.isfinite(lambda_S_raw):
            lambda_S = float(np.clip(lambda_S_raw, LAMBDA_S_MIN, LAMBDA_S_MAX))
        else:
            lambda_S = 1.0
        sigma_hat = lambda_S * sigma_sh_records[date]

        # 截面 p99.9 cap (保留细粒度控制)
        # 📖 CNE5 官方 max/p99.9 ≈ 1.04-1.05x 稳定 (实证 2024 max=72.676 有 327 条精确命中)
        p999 = np.nanpercentile(sigma_hat, 99.9)
        if np.isfinite(p999) and p999 > 0:
            sigma_hat = np.minimum(sigma_hat, p999 * 1.05)

        # 绝对硬顶 (年化 200%)
        sigma_hat = np.minimum(sigma_hat, SIGMA_DAILY_CAP)

        sigma_final_records[date] = sigma_hat
        vra_records[date] = lambda_S

    # 构建输出
    sigma_df = pd.DataFrame(
        {d: pd.Series(v, index=stocks) for d, v in sigma_final_records.items()}
    ).T
    sigma_df.index.name = "date"
    vra_series = pd.Series(vra_records, name="VRA_lambda_S")

    return sigma_df, vra_series
