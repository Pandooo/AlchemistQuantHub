#!/usr/bin/env python3
"""MC-JEPA 冻结表征岭回归探针、无标签 Beta 读出与原文口径回测对账工具。

严格对齐官方源码 `OpenFinMind/MC-JEPA/tools/eval_jepa_probe.py`:
  - 中心化闭式岭回归路径 (`ridge_path`, float64 特征分解, alphas = 10^[-6..4] × n)
  - 特征仅在训练集拟合均值/标准差并截断 [-10, 10]
  - 收益/Beta 标签按日截面 z-score 标准化并截断 [-5, 5]
  - 按验证期日均 RankIC 选最优正则系数 alpha*, 在测试期输出打分与每日 RankIC / RankICIR
  - 无标签 Beta 暴露: beta_hat_i = <b_i, b_bar> / ||b_bar||^2, 乘以窗口收盘价变异系数 CV_i
  - 原文口径对账回测 (Appendix D.3): 20 层重叠持仓, 每日新买预测前 7–8 只沪深300 股, 买 5bp / 卖 15bp
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def cross_sectional_zscore(values: np.ndarray, dates: np.ndarray, clip: float = 5.0) -> np.ndarray:
    """按交易日截面做样本标准差 z-score 并截断 (对齐 eval_jepa_probe.py Days.zscore)。"""
    s = pd.Series(values, dtype=np.float64)
    g = s.groupby(dates)
    mu = g.transform("mean")
    sd = g.transform("std").fillna(0.0)
    z = (s - mu) / (sd + 1e-8)
    return np.clip(z.to_numpy(dtype=np.float64), -clip, clip).astype(np.float32)


def daily_rank_ic(pred: np.ndarray, label: np.ndarray, dates: np.ndarray, min_count: int = 20) -> pd.Series:
    """按交易日计算 Spearman RankIC (对齐 eval_jepa_probe.py Days.corr)。"""
    df = pd.DataFrame({"date": dates, "pred": pred, "label": label}).dropna()
    out = {}
    for dt, grp in df.groupby("date", sort=True):
        if len(grp) < min_count:
            continue
        p = grp["pred"].rank(method="average").to_numpy(dtype=np.float64)
        y = grp["label"].rank(method="average").to_numpy(dtype=np.float64)
        p -= p.mean()
        y -= y.mean()
        den = np.sqrt(np.sum(p * p) * np.sum(y * y))
        if den > 1e-12:
            out[dt] = float(np.sum(p * y) / den)
    return pd.Series(out, dtype=np.float64).sort_index()


def ridge_path_numpy(x: np.ndarray, y: np.ndarray, alphas: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """闭式中心化岭回归路径 (float64 特征分解, 对齐 eval_jepa_probe.py:656-671)。"""
    x64 = x.astype(np.float64)
    y64 = y.astype(np.float64)
    n = len(x64)
    x_mean = x64.mean(axis=0)
    y_mean = float(y64.mean())
    xc = x64 - x_mean
    gram = xc.T @ xc
    xty = xc.T @ (y64 - y_mean)
    eig, vec = np.linalg.eigh(gram)
    eig = np.maximum(eig, 0.0)
    proj = vec.T @ xty
    weights = np.stack([vec @ (proj / (eig + a * n)) for a in alphas], axis=0)
    intercepts = y_mean - weights @ x_mean
    return weights.astype(np.float32), intercepts.astype(np.float32)


def fit_and_eval_ridge_probe(
    x_train: np.ndarray,
    y_train_raw: np.ndarray,
    d_train: np.ndarray,
    x_val: np.ndarray,
    y_val_raw: np.ndarray,
    d_val: np.ndarray,
    x_test: np.ndarray,
    y_test_raw: np.ndarray,
    d_test: np.ndarray,
    alphas: np.ndarray | None = None,
    min_count: int = 20,
) -> dict:
    """拟合中心化岭回归探针并输出训练/验证/测试三段指标与测试预测。"""
    if alphas is None:
        alphas = np.logspace(-6, 4, 11)

    mu = x_train.mean(axis=0)
    sd = x_train.std(axis=0) + 1e-6
    x_tr = np.clip((x_train - mu) / sd, -10.0, 10.0)
    x_va = np.clip((x_val - mu) / sd, -10.0, 10.0)
    x_te = np.clip((x_test - mu) / sd, -10.0, 10.0)

    y_tr_target = cross_sectional_zscore(y_train_raw, d_train, clip=5.0)
    weights, intercepts = ridge_path_numpy(x_tr, y_tr_target, alphas)

    val_scores = []
    for k in range(len(alphas)):
        pred_va = x_va @ weights[k] + intercepts[k]
        ic_va = daily_rank_ic(pred_va, y_val_raw, d_val, min_count=min_count)
        val_scores.append(float(ic_va.mean()) if len(ic_va) else -np.inf)

    best_k = int(np.argmax(val_scores))
    w_best, b_best = weights[best_k], intercepts[best_k]

    out = {"best_alpha": float(alphas[best_k]), "splits": {}}
    for name, xv, yv, dv in (
        ("train", x_tr, y_train_raw, d_train),
        ("val", x_va, y_val_raw, d_val),
        ("test", x_te, y_test_raw, d_test),
    ):
        pred = xv @ w_best + b_best
        ic_s = daily_rank_ic(pred, yv, dv, min_count=min_count)
        mean_ic = float(ic_s.mean()) if len(ic_s) else float("nan")
        std_ic = float(ic_s.std()) if len(ic_s) > 1 else float("nan")
        icir = float(mean_ic / std_ic) if (np.isfinite(std_ic) and std_ic > 1e-12) else float("nan")
        out["splits"][name] = {
            "rank_ic": mean_ic,
            "rank_icir": icir,
            "days": int(len(ic_s)),
            "rows": int(len(yv)),
        }
        if name == "test":
            out["test_pred"] = pred
    return out


def label_free_beta_scores(
    loadings: np.ndarray,
    close_cv: np.ndarray,
    dates: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """论文 Section 4.4 / Table 14 无标签 Beta 暴露读出: 返回 (raw_proj, rescaled_beta)。"""
    n = len(dates)
    raw_proj = np.full(n, np.nan, dtype=np.float64)
    df_idx = pd.Series(np.arange(n)).groupby(dates)
    for _, idxs in df_idx:
        arr = idxs.to_numpy()
        b = loadings[arr].astype(np.float64)
        b_bar = b.mean(axis=0)
        denom = float(np.dot(b_bar, b_bar))
        if denom > 1e-12:
            raw_proj[arr] = (b @ b_bar) / denom
    rescaled = raw_proj * close_cv.astype(np.float64)
    return raw_proj, rescaled
