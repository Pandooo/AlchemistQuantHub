"""
Barra CNE6 因子协方差矩阵估计。

四步流程 📖下篇p5:
  Step 1: 指数加权协方差矩阵 📖公式(7)
  Step 2: Newey-West 调整（两次） 📖公式(8-10)
  Step 3: 特征值风险调整 (Monte Carlo) 📖公式(11-19)
  Step 4: 波动率偏误调整 (VRA) 📖公式(20-22)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .algo_config import (
    TAU_F_P, H_F, TAU_F_G, LAG_RHO, LAG_SIGMA,
    TAU_VRA_F, VRA_WINDOW, MC_SIMULATIONS,
)


def _exp_weights(n: int, halflife: float) -> np.ndarray:
    """指数衰减权重 (归一化, index 0=最旧, n-1=最新)。"""
    lam = 0.5 ** (1.0 / halflife)
    w = lam ** np.arange(n - 1, -1, -1, dtype=np.float64)
    return w / w.sum()


# ── Step 1: 指数加权协方差 📖下篇p4 公式(7) ──────────────

def exp_weighted_cov(
    returns: np.ndarray,  # (T, K)
    halflife: float,
) -> np.ndarray:
    """
    指数加权协方差矩阵 (K × K)。

    F_{kl}^(0) = Σ λ^{T-s} (f_k,s - f̄_k)(f_l,s - f̄_l) / Σ λ^{T-s}
    """
    w = _exp_weights(returns.shape[0], halflife)
    f_mean = w @ returns                        # (K,) 加权均值
    centered = returns - f_mean                  # (T, K)
    return (centered * w[:, None]).T @ centered  # (K, K)


# ── Step 2: Newey-West 调整 📖下篇p5 公式(8-10) ─────────

def _nw_correction(
    returns: np.ndarray,  # (T, K)
    halflife: float,
    lag: int,
) -> np.ndarray:
    """
    NW 交叉自协方差修正项。

    F^(NW) = Σ_{Δ=1}^{lag} (1 - Δ/(lag+1)) · (C_{+Δ} + C_{-Δ})  📖公式(8)
    C_{kl,+Δ} = cov_w(f_{k,t-Δ}, f_{l,t})                         📖公式(9)
    C_{-Δ} = C_{+Δ}^T
    """
    w = _exp_weights(returns.shape[0], halflife)
    f_mean = w @ returns
    centered = returns - f_mean

    K = returns.shape[1]
    nw = np.zeros((K, K))
    for delta in range(1, lag + 1):
        bartlett = 1.0 - delta / (lag + 1)
        f_lag = centered[:-delta]          # f_{t-Δ}
        f_cur = centered[delta:]           # f_t
        w_sub = w[delta:]                  # 权重对齐到 t
        w_norm = w_sub / w_sub.sum()
        C_pos = (f_lag * w_norm[:, None]).T @ f_cur  # (K, K)
        nw += bartlett * (C_pos + C_pos.T)           # C_{-Δ} = C_{+Δ}^T
    return nw


def newey_west_cov(
    returns: np.ndarray,
    halflife: float,
    lag: int,
) -> np.ndarray:
    """NW 调整后协方差 = 基础加权协方差 + NW修正项。"""
    return exp_weighted_cov(returns, halflife) + _nw_correction(returns, halflife, lag)


def _decompose_corr_vol(cov: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """从协方差矩阵提取 (相关系数矩阵, 波动率向量)。"""
    vol = np.sqrt(np.maximum(np.diag(cov), 0.0))
    safe = np.where(vol > 1e-15, vol, 1e-15)
    corr = cov / np.outer(safe, safe)
    corr = (corr + corr.T) / 2.0
    np.fill_diagonal(corr, 1.0)
    return corr, vol


def two_pass_nw(returns: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    两次 NW 调整 📖下篇p7 公式(10)。

    Pass 1: lag_ρ=2, τ_P=200 → 相关系数矩阵 Corr
    Pass 2: lag_σ=1, τ_G=42  → 波动率向量 σ
    F^(1) = diag(σ) · Corr · diag(σ)

    Returns: (corr, vol)
    """
    # 脚注1: 第一次NW用 τ_F_P=200 📖下篇p7
    corr, _ = _decompose_corr_vol(newey_west_cov(returns, TAU_F_P, LAG_RHO))
    # 脚注2: 第二次NW用 τ_F_G=42 📖下篇p7
    _, vol = _decompose_corr_vol(newey_west_cov(returns, TAU_F_G, LAG_SIGMA))
    return corr, vol


# ── Step 3: 特征值风险调整 📖下篇p6-10 公式(11-19) ──────

def eigenvalue_risk_adjust(
    corr: np.ndarray,
    T_eff: int,
    mc_sims: int = MC_SIMULATIONS,
    seed: int = 42,
) -> np.ndarray:
    """
    对**相关矩阵**做特征值风险调整 📖下篇p10。

    关键: 对相关矩阵（而非协方差矩阵）做调整，
    因为因子波动率差异大时直接对协方差调整效果有限 📖下篇p10。

    流程:
      (1) 特征分解: Corr = U D U^T   📖公式(11-12)
      (2) M次 Monte Carlo:
          - b_m ~ N(0,D), f_m = U·b_m 📖公式(13)
          - F_m = cov(f_m)             📖公式(14)
          - D_m = U_m^T F_m U_m        📖公式(15)
          - D̃_m = U_m^T Corr U_m      📖公式(16)
      (3) v(k) = sqrt(mean(D̃_m(k)/D_m(k)))  📖公式(17)
      (4) D̃ = v² · D                  📖公式(18)
      (5) Corr_adj = U D̃ U^T          📖公式(19)
    """
    K = corr.shape[0]
    rng = np.random.default_rng(seed)

    # (1) 特征分解 (升序 → 转为降序)
    evals, U = np.linalg.eigh(corr)
    idx = np.argsort(evals)[::-1]
    evals = np.maximum(evals[idx], 1e-10)
    U = U[:, idx]

    # (2) Monte Carlo
    bias_ratio_sum = np.zeros(K)
    for _ in range(mc_sims):
        # 生成模拟因子收益: b ~ N(0,D), f = U·b 📖公式(13)
        b = rng.normal(size=(K, T_eff)) * np.sqrt(evals)[:, None]
        f = U @ b                            # (K, T_eff)
        f -= f.mean(axis=1, keepdims=True)   # 中心化
        F_m = (f @ f.T) / T_eff             # 模拟协方差 📖公式(14)

        # 模拟特征分解 📖公式(15)
        d_m, u_m = np.linalg.eigh(F_m)
        i_m = np.argsort(d_m)[::-1]
        d_m = np.maximum(d_m[i_m], 1e-10)
        u_m = u_m[:, i_m]

        # 真实风险在模拟特征向量上的投影 📖公式(16)
        d_tilde = np.diag(u_m.T @ corr @ u_m)
        d_tilde = np.maximum(d_tilde, 1e-10)

        # 累积 D̃_m(k) / D_m(k) 📖公式(17)
        bias_ratio_sum += d_tilde / d_m

    # (3) v²(k) = mean(D̃/D)
    v_sq = bias_ratio_sum / mc_sims

    # (4) 调整特征值: D̃ = v² · D 📖公式(18)
    D_adj = v_sq * evals

    # (5) 还原: Corr_adj = U D̃ U^T 📖公式(19)
    corr_adj = (U * D_adj) @ U.T

    # 归一化对角线为 1
    corr_adj = (corr_adj + corr_adj.T) / 2.0
    d_diag = np.sqrt(np.maximum(np.diag(corr_adj), 1e-15))
    corr_adj /= np.outer(d_diag, d_diag)
    np.fill_diagonal(corr_adj, 1.0)
    return corr_adj


# ── Step 4: VRA 📖下篇p11 公式(20-22) ────────────────────

def compute_bias_stats(
    factor_returns: np.ndarray,  # (T, K)
    predicted_vol: np.ndarray,   # (T, K) 每日预测波动率
) -> np.ndarray:
    """
    截面偏差统计量 B_t^F 📖公式(20)。

    B_t^F = sqrt(1/K · Σ_k (f_{k,t} / σ_{k,t})²)
    """
    safe_vol = np.where(predicted_vol > 1e-15, predicted_vol, 1e-15)
    standardized_sq = (factor_returns / safe_vol) ** 2  # (T, K)
    return np.sqrt(np.mean(standardized_sq, axis=1))    # (T,)


def compute_vra_lambda(
    B: np.ndarray,               # (n,) 偏差统计量序列
    tau_vra: float = TAU_VRA_F,
    window: int = VRA_WINDOW,
) -> float:
    """
    VRA 调整系数 λ_F 📖公式(21)。

    λ_F = sqrt(Σ_t (B_t^F)² · w_t)
    w_t: 指数权重, 半衰期 τ_VRA_F=4, 窗口60日。
    """
    if len(B) > window:
        B = B[-window:]
    if len(B) == 0:
        return 1.0
    w = _exp_weights(len(B), tau_vra)
    return float(np.sqrt(w @ (B ** 2)))


# ── 辅助: 滚动 NW 波动率 ─────────────────────────────────

def rolling_nw_vol(
    factor_returns_df: pd.DataFrame,
    halflife: float = TAU_F_G,
    lag: int = LAG_SIGMA,
    max_window: int = H_F,
    min_obs: int = 60,
) -> pd.DataFrame:
    """
    滚动计算 NW 调整后的因子波动率 (用于 VRA)。

    vol_df[t] 基于 data[t-max_window+1 : t+1] 计算,
    代表对 t+1 日的波动率预测 📖下篇p11。

    Returns: (date × factor) 波动率 DataFrame
    """
    fr = factor_returns_df.values.astype(np.float64)
    T, K = fr.shape
    vol_arr = np.full((T, K), np.nan)

    for t in range(min_obs - 1, T):
        start = max(0, t - max_window + 1)
        window = fr[start:t + 1]
        if window.shape[0] < min_obs:
            continue
        # 只需对角线 (波动率), 但需完整 NW 协方差
        cov = newey_west_cov(window, halflife, lag)
        vol_arr[t] = np.sqrt(np.maximum(np.diag(cov), 0.0))

    return pd.DataFrame(
        vol_arr, index=factor_returns_df.index,
        columns=factor_returns_df.columns,
    )


# ── 单日估计 ──────────────────────────────────────────────

def estimate_at_date(
    factor_returns_df: pd.DataFrame,
    target_date: pd.Timestamp,
    vol_df: pd.DataFrame,
    h: int = H_F,
    mc_sims: int = MC_SIMULATIONS,
) -> dict:
    """
    在指定日期估计因子协方差矩阵 (4步完整流水线)。

    Returns dict:
        cov      — (K,K) 最终因子协方差矩阵
        corr     — (K,K) NW 相关系数矩阵 (Step 2)
        corr_adj — (K,K) 特征值调整后相关矩阵 (Step 3)
        vol_nw   — (K,)  NW 波动率 (Step 2)
        vol_final— (K,)  VRA 调整后波动率 (Step 4)
        lambda_F — float VRA 调整系数
    """
    dates = factor_returns_df.index
    t_idx = dates.get_loc(target_date)
    start = max(0, t_idx - h + 1)
    fr = factor_returns_df.iloc[start:t_idx + 1].values.astype(np.float64)
    T = fr.shape[0]

    # Step 1 + 2: 两次 NW 调整
    corr, vol = two_pass_nw(fr)

    # Step 3: 特征值风险调整 (对相关矩阵) 📖下篇p10
    corr_adj = eigenvalue_risk_adjust(corr, T_eff=T, mc_sims=mc_sims)

    # Step 4: VRA
    lambda_F = _compute_vra_at_date(
        factor_returns_df, vol_df, t_idx)

    # 最终协方差: λ² · diag(σ) · Corr_adj · diag(σ) 📖公式(22)
    vol_final = lambda_F * vol
    cov_final = (lambda_F ** 2) * (np.outer(vol, vol) * corr_adj)

    return {
        "cov": cov_final,
        "corr": corr,
        "corr_adj": corr_adj,
        "vol_nw": vol,
        "vol_final": vol_final,
        "lambda_F": lambda_F,
    }


def _compute_vra_at_date(
    factor_returns_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    t_idx: int,
) -> float:
    """在 t_idx 处计算 VRA λ_F。

    σ_{k,t} = vol_df[t-1] (前一日模型预测)
    B_t = sqrt(1/K Σ (f_{k,t}/σ_{k,t})²)
    """
    # VRA 窗口: 需要 predicted_vol[t-1] 和 actual_return[t]
    # 即 (vol[vra_start-1 .. t_idx-1], ret[vra_start .. t_idx])
    vra_start = max(1, t_idx - VRA_WINDOW + 1)

    pred_vol = vol_df.iloc[vra_start - 1:t_idx].values      # (W, K) vol at t-1
    actual_ret = factor_returns_df.iloc[vra_start:t_idx + 1].values  # (W, K) ret at t

    # 对齐长度
    n = min(pred_vol.shape[0], actual_ret.shape[0])
    if n < 10:
        return 1.0
    pred_vol = pred_vol[-n:]
    actual_ret = actual_ret[-n:]

    # 过滤有效行
    valid = np.all(np.isfinite(pred_vol) & (pred_vol > 0), axis=1)
    if valid.sum() < 10:
        return 1.0

    B = compute_bias_stats(actual_ret[valid], pred_vol[valid])
    return compute_vra_lambda(B)


# ── 逐日批量估计 ──────────────────────────────────────────

def run_daily_factor_covariance(
    factor_returns_df: pd.DataFrame,
    target_dates: pd.DatetimeIndex | None = None,
    h: int = H_F,
    mc_sims: int = MC_SIMULATIONS,
) -> tuple[dict, pd.DataFrame, pd.Series]:
    """
    逐日估计因子协方差矩阵。

    Returns:
        cov_dict  — {date: (K,K) ndarray}
        vol_df    — (date × factor) VRA调整后波动率
        vra_series— (date,) VRA lambda
    """
    print("  Step A: 计算滚动 NW 波动率 (用于 VRA)...")
    vol_rolling = rolling_nw_vol(factor_returns_df)
    n_valid_vol = vol_rolling.notna().all(axis=1).sum()
    print(f"    有效波动率天数: {n_valid_vol}")

    if target_dates is None:
        min_start = h + VRA_WINDOW
        if min_start >= len(factor_returns_df):
            raise ValueError(
                f"数据不足: 需要 {min_start} 天, 实际 {len(factor_returns_df)} 天")
        target_dates = factor_returns_df.index[min_start:]

    cols = factor_returns_df.columns.tolist()
    cov_dict = {}
    vol_records = []
    vra_records = []
    valid_dates = []

    n_total = len(target_dates)
    print(f"  Step B: 逐日估计协方差 ({n_total} 日, MC={mc_sims}, Par-2 并行)...")

    # Par-2: 预先过滤合法日期, 然后 joblib threading 并行 (numpy 释放 GIL)
    valid_targets = [
        d for d in target_dates
        if d in factor_returns_df.index
        and factor_returns_df.index.get_loc(d) >= h - 1
    ]

    from joblib import Parallel, delayed

    def _safe_estimate(d):
        try:
            return d, estimate_at_date(factor_returns_df, d, vol_rolling, h, mc_sims)
        except (ValueError, np.linalg.LinAlgError) as e:
            return d, None

    # threading backend: factor_returns_df/vol_rolling 共享只读, 无需 pickle
    batched = Parallel(n_jobs=-1, prefer="threads", verbose=5)(
        delayed(_safe_estimate)(d) for d in valid_targets
    )
    for d, result in batched:
        if result is None:
            print(f"    {d}: SKIP (linalg/value error)")
            continue
        cov_dict[d] = result["cov"]
        vol_records.append(result["vol_final"])
        vra_records.append(result["lambda_F"])
        valid_dates.append(d)

    if not valid_dates:
        raise ValueError("No valid dates for covariance estimation")

    vol_df = pd.DataFrame(vol_records, index=valid_dates, columns=cols)
    vra_series = pd.Series(vra_records, index=valid_dates, name="VRA_lambda")
    return cov_dict, vol_df, vra_series
