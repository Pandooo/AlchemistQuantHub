"""兴业高频研究系列十 · 分钟级成交异常 × 分歧状态的 11 个日频原始值 (owner: XYHF10_MINUTE_ANOMALY)。

研究项目: ``factor/panyue/xy_hf10_anomaly_dispersion`` (SPEC §4 / §5.5)。
上游: 米筐 1 分钟 raw ``cn_cs_quote_1m`` (不复权, 240 根/日)。因子层只对本类产出做 10 日均值。

逐股逐日 (每天全市场一批, 向量化):
  ① 条件分位数回归 q ∈ {0.2, 0.8}: V_rel ~ [1, r, V_rel_{t-1}, 开盘 30 分钟哑变量, 收盘 30 分钟哑变量]
     批量 Mehrotra 原始-对偶内点法求解线性规划, 收敛后按基点 (对偶变量严格在 (0,1) 内的 p 个观测) 精确还原顶点解
  ② CSAD 分组 OLS (早盘 09:31-10:00 / 后续 10:01-15:00): |r_i − r_m| ~ [1, |r_m|, 100 r_m²]  (自变量全市场共用)
  ③ 分钟级稀疏回归: |r_i − r_m| ~ β|r_m| + γ_t r_m²,  ‖γ‖₀ ≤ 40, 无截距; 剪接交换 (splicing) 求解
  ④ 分歧命中计数 (未来 5 分钟) + 当日截面 Beta 先验的经验贝叶斯收缩

首分钟收益 (SPEC 0.3.0 §4.4①): 主口径含隔夜跳空 C₁/昨收−1; 分组回归与稀疏回归另存开盘价口径 C₁/O₁−1 的结果 (fma_* 列),
r2 对照后由 DISPERSION_FIRST_MINUTE 决定分歧类 / 分歧命中类取哪一套 (只影响装配, 不必重算)。
日内相关系数 (SPEC 0.3.0 §4.4⑩): 主口径线性相关, 秩相关另存为 *_spearman 对照。

逐日结果先落「日级中间缓存」(杂项 cache, 断点续跑; 含锚点诊断列), 再拼成 14 个 matrix;
2021-07 起另存逐分钟状态 (收益 / 分歧状态 / 放量标记, <版本>_minute/), 供 SPEC §10 L2 扩展复用。
预计算可脱离 build 单独并行跑:
    .venv/bin/python3 matrix/derived/xyhf10_minute_anomaly.py stage --years 2017 2018 --workers 4
"""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

STAGE_VERSION = "v3"   # v3: 首分钟含隔夜跳空 + 开盘价口径另存 fma_*; 日内相关改回线性为主、秩相关另存 *_spearman (SPEC 0.3.0)
# v2: 日内相关秩相关为主 (SPEC 0.2.0); v1: 线性相关、首分钟开盘价口径
_RAW_1M = ".data/raw/ricequant/cn_cs_quote_1m"
_RAW_COLS = ["secu_code", "datetime", "open", "close", "volume", "total_turnover", "num_trades"]
_BUILD_START = pd.Timestamp("2017-01-01")
NUM_TRADES_START = pd.Timestamp("2021-06-25")   # 米筐官方分钟成交笔数起点; 此前转译段零星非零值来源不明, 一律不用
_PREFIX = "xyhf10_cn_eq_stock_anomaly_1d_"
PREV_CLOSE_MATRIX = "ricequant_cn_eq_stock_quote_1d_prev_close"   # 首分钟含跳空口径的分母 (交易所除权后的前收)
FIRST_MINUTE_MAIN = "B"            # 日级缓存主列: B = C₁/昨收−1 (含隔夜跳空), A = C₁/O₁−1
DISPERSION_FIRST_MINUTE = "B"      # 装配 matrix 时分歧类 / 分歧命中类取哪套: "B" = 主列, "A" = fma_* 列 (r2 对照后定)
MINUTE_STATE_START = pd.Timestamp("2021-07-01")   # 逐分钟状态只存这之后 (SPEC §10 L2 第一层 2021-07-23 起)

# ── SPEC.3 参数 ──────────────────────────────────────────────
N_MINUTES = 240
QR_QUANTILES = (0.2, 0.8)
OPEN_DUMMY_MINUTES = 30
CLOSE_DUMMY_MINUTES = 30
CSAD_R2_SCALE = 100.0
MORNING_MINUTES = 30            # 09:31-10:00
SPARSE_S = 40
SPLICE_EXCHANGE_MAX = 5
ONSET_HORIZON = 5
PSEUDO_HIT, PSEUDO_N = 0.5, 1.0
BAYES_MIN_N_EVENT, BAYES_MIN_N_CONTROL = 3, 5
BAYES_KAPPA_CLIP = (5.0, 200.0)
BAYES_VBETWEEN_FLOOR = 1e-8
CORR_MIN_PAIRS, STD_MIN_N = 3, 2
DIAG_MID_QR_WINDOW = (pd.Timestamp("2025-01-01"), pd.Timestamp("2025-05-31"))   # 锚点 A2b 只在该窗口额外跑 q=0.5

FACTOR_FIELDS = (
    "vr_quantile_resid_corr",
    "vr_q80_ret_corr",
    "lr_score_mor",
    "lr_beta2_aft_minus_mor",
    "sr_dispersion_stdnumtrades",
    "sr_dispersion_mean_vwap",
    "sr_dispersion_volume_absret_corr",
    "highvol_onset",
    "lowvol_onset",
    "bayes_highvol_onset",
    "bayes_lowvol_onset",
    "vr_quantile_resid_corr_spearman",
    "vr_q80_ret_corr_spearman",
    "sr_dispersion_volume_absret_corr_spearman",
)
# 受首分钟口径影响、另存开盘价口径 (fma_) 的字段; 分组回归两列不在装配切换范围内 (恒取主列)
FMA_FIELDS = (
    "lr_score_mor", "lr_beta2_aft_minus_mor",
    "sr_dispersion_stdnumtrades", "sr_dispersion_mean_vwap",
    "sr_dispersion_volume_absret_corr", "sr_dispersion_volume_absret_corr_spearman",
    "highvol_onset", "lowvol_onset", "bayes_highvol_onset", "bayes_lowvol_onset",
)
DISPERSION_FIELDS = FMA_FIELDS[2:]


# ═════════════════════════ 求解器 ═════════════════════════

def qr_batched(X: np.ndarray, Y: np.ndarray, q: float, max_iter: int = 100, tol: float = 1e-11):
    """批量分位数回归 (每行一个独立问题)。X: (S, n, p), Y: (S, n)。

    解 min_b Σ ρ_q(y − Xb) 的对偶 LP:  min c'x  s.t. A x = b, 0 ≤ x ≤ 1
    (A = X', c = −y, b = (1−q) X'1); 系数 = −(等式约束的对偶变量)。
    Mehrotra 预测-校正; 收敛后用 x ∈ (0,1) 的 p 个基点精确解 X_B β = y_B (顶点解, 基点残差恰为 0)。
    返回 beta (S,p), resid (S,n), ok (S,) bool。
    """
    S, n, p = X.shape
    scale = np.sqrt((X ** 2).mean(axis=1))
    scale[scale == 0] = 1.0
    Xs = X / scale[:, None, :]
    A = np.ascontiguousarray(Xs.transpose(0, 2, 1))            # (S, p, n)
    c = -Y
    x = np.full((S, n), 1.0 - q)
    s = 1.0 - x
    b = np.einsum("spn,sn->sp", A, x)
    AAt = np.einsum("spn,sqn->spq", A, A)
    ridge = 1e-10 * np.trace(AAt, axis1=1, axis2=2)[:, None, None] * np.eye(p)[None]   # 退化列 (如全天一字板 r≡0) 防奇异
    y = np.linalg.solve(AAt + ridge, np.einsum("spn,sn->sp", A, c)[..., None])[..., 0]
    r = c - np.einsum("spn,sp->sn", A, y)
    off = np.abs(r).mean(axis=1, keepdims=True) + 1e-12
    z = np.maximum(r, 0) + off
    w = np.maximum(-r, 0) + off
    active = np.ones(S, bool)
    failed = np.zeros(S, bool)
    eta = 0.99995

    def _step(v, dv):
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.where(dv < 0, -v / dv, np.inf)
        return np.minimum(1.0, ratio.min(axis=1))

    for _ in range(max_iter):
        idx = np.flatnonzero(active)
        if idx.size == 0:
            break
        Aa, ca, ba = A[idx], c[idx], b[idx]
        xa, sa, ya, za, wa = x[idx], s[idx], y[idx], z[idx], w[idx]
        rp = ba - np.einsum("spn,sn->sp", Aa, xa)
        rd = ca - np.einsum("spn,sp->sn", Aa, ya) - za + wa
        theta = np.minimum(1.0 / (za / xa + wa / sa), 1e14)     # 接近收敛时基点权重趋于无穷, 截断防溢出
        M = np.einsum("spn,sn,sqn->spq", Aa, theta, Aa)
        M += 1e-12 * np.trace(M, axis1=1, axis2=2)[:, None, None] * np.eye(p)[None]
        try:
            Minv = np.linalg.inv(M)
        except np.linalg.LinAlgError:
            Minv = np.linalg.pinv(M)

        def _solve(rxz, rsw):
            rho = rd - rxz / xa + rsw / sa
            rhs = rp + np.einsum("spn,sn->sp", Aa, theta * rho)
            dy = np.einsum("spq,sq->sp", Minv, rhs)
            dx = theta * (np.einsum("spn,sp->sn", Aa, dy) - rho)
            dz = (rxz - za * dx) / xa
            dw = (rsw + wa * dx) / sa
            return dx, dy, dz, dw

        mu = ((xa * za).sum(1) + (sa * wa).sum(1)) / (2 * n)
        dxa, _, dza, dwa = _solve(-xa * za, -sa * wa)
        ap = np.minimum(_step(xa, dxa), _step(sa, -dxa))
        ad = np.minimum(_step(za, dza), _step(wa, dwa))
        mu_aff = (((xa + ap[:, None] * dxa) * (za + ad[:, None] * dza)).sum(1)
                  + ((sa - ap[:, None] * dxa) * (wa + ad[:, None] * dwa)).sum(1)) / (2 * n)
        sigma = np.clip((mu_aff / mu) ** 3, 0.0, 1.0)
        sm = (sigma * mu)[:, None]
        dx, dy, dz, dw = _solve(sm - xa * za - dxa * dza, sm - sa * wa + dxa * dwa)
        ap = np.minimum(1.0, eta * np.minimum(_step(xa, dx), _step(sa, -dx)))
        ad = np.minimum(1.0, eta * np.minimum(_step(za, dz), _step(wa, dw)))
        x[idx] = xa + ap[:, None] * dx
        s[idx] = sa - ap[:, None] * dx          # 上界松弛单独递推: x→1 时 1−x 会被浮点吞成 0
        y[idx] = ya + ad[:, None] * dy
        z[idx] = za + ad[:, None] * dz
        w[idx] = wa + ad[:, None] * dw
        pobj = (ca * x[idx]).sum(1)
        dobj = (ba * y[idx]).sum(1) - w[idx].sum(1)
        gap = np.abs(pobj - dobj) / (1.0 + np.abs(pobj))
        done = gap < tol
        broken = ~(np.isfinite(x[idx]).all(1) & np.isfinite(y[idx]).all(1) & np.isfinite(gap))
        active[idx[done]] = False
        if broken.any():                                        # 数值失败 → 退出内点法, 交给精确 LP 兜底
            active[idx[broken]] = False
            failed[idx[broken]] = True

    beta = -y / scale
    ok = ~active & ~failed
    beta[~ok] = np.nan
    # 顶点还原: 恰有 p 个 x 严格在 (0,1) 内 → 精确解基点方程
    frac = (x > 1e-6) & (x < 1 - 1e-6)
    nb = frac.sum(1)
    cand = np.flatnonzero((nb == p) & ok)
    if cand.size:
        bidx = np.argsort(~frac[cand], axis=1, kind="stable")[:, :p]
        XB = np.take_along_axis(X[cand], bidx[:, :, None], axis=1)
        yB = np.take_along_axis(Y[cand], bidx, axis=1)
        try:
            bB = np.linalg.solve(XB, yB[..., None])[..., 0]
            obj_old = _qr_obj(Y[cand] - np.einsum("snp,sp->sn", X[cand], beta[cand]), q)
            obj_new = _qr_obj(Y[cand] - np.einsum("snp,sp->sn", X[cand], bB), q)
            better = np.isfinite(obj_new) & (obj_new <= obj_old * (1 + 1e-9) + 1e-12)
            beta[cand[better]] = bB[better]
        except np.linalg.LinAlgError:
            pass
    bad = np.flatnonzero(~ok)
    if bad.size:
        from scipy.optimize import linprog
        for i in bad:
            if not (np.isfinite(X[i]).all() and np.isfinite(Y[i]).all()):
                continue
            cvec = np.r_[np.zeros(p), q * np.ones(n), (1 - q) * np.ones(n)]
            Aeq = np.hstack([X[i], np.eye(n), -np.eye(n)])
            lp = linprog(cvec, A_eq=Aeq, b_eq=Y[i], bounds=[(None, None)] * p + [(0, None)] * (2 * n), method="highs")
            if lp.status == 0:
                beta[i] = lp.x[:p]
                ok[i] = True
    resid = Y - np.einsum("snp,sp->sn", X, beta)
    resid[np.abs(resid) < 1e-11] = 0.0
    resid[~ok] = np.nan
    return beta, resid, ok


def _qr_obj(resid: np.ndarray, q: float) -> np.ndarray:
    return np.where(resid >= 0, q * resid, (q - 1) * resid).sum(axis=-1)


def _trimmed_loss(Y: np.ndarray, a: np.ndarray, beta: np.ndarray, ss: int, cand: np.ndarray) -> np.ndarray:
    """给定 β (S, G): 剔除残差平方最大的 ss 个候选分钟后的残差平方和 → (S, G)。"""
    d2 = (Y[:, None, :] - beta[:, :, None] * a[None, None, :]) ** 2          # (S, G, T)
    tot = d2.sum(2)
    if ss == 0:
        return tot
    dc = np.where(cand[None, None, :], d2, -np.inf)
    top = np.partition(dc, dc.shape[2] - ss, axis=2)[:, :, -ss:]
    return tot - top.sum(2)


def splice_batched(Y: np.ndarray, a: np.ndarray, s: int = SPARSE_S, kmax: int = SPLICE_EXCHANGE_MAX,
                   max_iter: int = 200, n_grid: int = 96, n_starts: int = 4):
    """批量求解 min Σ_t (y_t − β a_t − γ_t a_t²)²  s.t. ‖γ‖₀ ≤ s  (a = |r_m|, 全市场共用, 无截距)。

    二次项列为对角, 支撑集内分钟被各自 γ_t 精确拟合 → 问题等价于「剔除 s 个分钟后过原点回归」;
    两类剪接代价 (剔除 / 纳入) 都等于该分钟当前残差平方的一半 (与列缩放无关)。
    步骤: ① 起点 = 在 β 网格 (全样本 OLS + y/a 的分位点) 上取剔除后损失最小的 β, 支撑集 = 该 β 下残差最大的 s 个分钟;
          ② 剪接交换: 每轮试 k = 1…kmax 个「支撑集内代价最小 ↔ 支撑集外收益最大」交换, 取损失最小者;
          ③ 剪接停住后做一次整组重选 (当前 β 下残差最大的 s 个), 若损失下降则回到 ②; 两者都不再下降即停。
    a_t = 0 的分钟二次项列全零, γ_t 固定为 0, 不进候选。返回 gamma (S,T), beta (S,), n_iter (S,)。
    """
    S_, T = Y.shape
    cand = a > 0
    ncand = int(cand.sum())
    ss = min(s, ncand)
    ay, aa, yy = Y * a, np.broadcast_to(a * a, Y.shape), Y * Y
    tot_ay, tot_aa, tot_yy = ay.sum(1), aa.sum(1), yy.sum(1)
    sup = np.zeros((S_, T), bool)
    n_iter = np.zeros(S_, int)
    if ss == 0 or ss >= ncand:
        sup[:, cand] = ss > 0
    else:
        # ① 网格起点 (分块控制内存)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.where(cand[None, :], Y / a[None, :], np.nan)
            b_ols = np.where(tot_aa > 0, tot_ay / tot_aa, 0.0)
        qs = np.linspace(0.02, 0.98, n_grid - 1)
        grid = np.concatenate([b_ols[:, None], np.nanquantile(ratio, qs, axis=1).T], axis=1)
        start_b = np.empty((S_, n_starts))
        for lo in range(0, S_, 400):
            sl = slice(lo, min(S_, lo + 400))
            L = _trimmed_loss(Y[sl], a, grid[sl], ss, cand)
            order = np.argsort(L, axis=1)[:, :n_starts]
            start_b[sl] = np.take_along_axis(grid[sl], order, axis=1)
        best_loss = np.full(S_, np.inf)
        best_sup = np.zeros((S_, T), bool)
        for st in range(n_starts):
            sup = np.zeros((S_, T), bool)
            d2 = np.where(cand[None, :], (Y - start_b[:, st, None] * a) ** 2, -np.inf)
            np.put_along_axis(sup, np.argpartition(-d2, ss - 1, axis=1)[:, :ss], True, axis=1)
            sup, it_st = _splice_refine(Y, a, sup, cand, ss, kmax, max_iter, ay, aa, yy, tot_ay, tot_aa, tot_yy)
            n_iter += it_st
            _, num_f, den_f = _fit_rows(np.arange(S_), sup, tot_ay, tot_aa, ay, aa)
            loss_f = (tot_yy - (yy * sup).sum(1)) - np.where(den_f > 0, num_f * num_f / den_f, 0.0)
            better = loss_f < best_loss
            best_loss[better] = loss_f[better]
            best_sup[better] = sup[better]
        sup = best_sup

    beta, _, _ = _fit_rows(np.arange(S_), sup, tot_ay, tot_aa, ay, aa)
    resid = Y - beta[:, None] * a
    with np.errstate(divide="ignore", invalid="ignore"):
        gamma = np.where(sup, resid / (a * a)[None, :], 0.0)
    return gamma, beta, n_iter


def _splice_refine(Y, a, sup, cand, ss, kmax, max_iter, ay, aa, yy, tot_ay, tot_aa, tot_yy):
    """从给定支撑集出发做剪接交换 + 整组重选, 直到损失不再下降。返回 (sup, 每行迭代次数)。"""
    S_ = Y.shape[0]
    n_iter = np.zeros(S_, int)
    if True:
        active = np.ones(S_, bool)
        for _ in range(max_iter):
            idx = np.flatnonzero(active)
            if idx.size == 0:
                break
            sp = sup[idx]
            beta, num, den = _fit_rows(idx, sp, tot_ay, tot_aa, ay, aa)
            yy_out = tot_yy[idx] - (yy[idx] * sp).sum(1)
            loss = yy_out - np.where(den > 0, num * num / den, 0.0)
            d2 = (Y[idx] - beta[:, None] * a) ** 2
            in_d2 = np.where(sp, d2, np.inf)
            out_d2 = np.where(~sp & cand[None, :], d2, -np.inf)
            in_ord = np.argsort(in_d2, axis=1)[:, :kmax]
            out_ord = np.argsort(-out_d2, axis=1)[:, :kmax]
            tk = lambda M_, o: np.take_along_axis(M_, o, axis=1)
            c_num = np.cumsum(tk(ay[idx], in_ord) - tk(ay[idx], out_ord), axis=1)
            c_den = np.cumsum(tk(aa[idx], in_ord) - tk(aa[idx], out_ord), axis=1)
            c_yy = np.cumsum(tk(yy[idx], in_ord) - tk(yy[idx], out_ord), axis=1)
            valid_k = np.cumprod(np.isfinite(tk(in_d2, in_ord)) & np.isfinite(tk(out_d2, out_ord)), axis=1).astype(bool)
            n_k, d_k, y_k = num[:, None] + c_num, den[:, None] + c_den, yy_out[:, None] + c_yy
            with np.errstate(divide="ignore", invalid="ignore"):
                loss_k = np.where(d_k > 0, y_k - n_k * n_k / d_k, y_k)
            loss_k = np.where(valid_k, loss_k, np.inf)
            # ③ 整组重选候选
            d2c = np.where(cand[None, :], d2, -np.inf)
            sup_c = np.zeros_like(sp)
            np.put_along_axis(sup_c, np.argpartition(-d2c, ss - 1, axis=1)[:, :ss], True, axis=1)
            _, num_c, den_c = _fit_rows(idx, sup_c, tot_ay, tot_aa, ay, aa)
            loss_c = (tot_yy[idx] - (yy[idx] * sup_c).sum(1)) - np.where(den_c > 0, num_c * num_c / den_c, 0.0)
            kbest = np.argmin(loss_k, axis=1)
            lbest = loss_k[np.arange(idx.size), kbest]
            thr = loss * (1 - 1e-10) - 1e-30
            use_splice = lbest < thr
            use_c = ~use_splice & (loss_c < thr)
            n_iter[idx] += 1
            for kk in range(kmax):
                rows = np.flatnonzero(use_splice & (kbest == kk))
                if rows.size == 0:
                    continue
                sub = sup[idx[rows]]
                np.put_along_axis(sub, in_ord[rows, : kk + 1], False, axis=1)
                np.put_along_axis(sub, out_ord[rows, : kk + 1], True, axis=1)
                sup[idx[rows]] = sub
            sup[idx[use_c]] = sup_c[use_c]
            active[idx[~use_splice & ~use_c]] = False
    return sup, n_iter


def _fit_rows(idx, sp, tot_ay, tot_aa, ay, aa):
    num = tot_ay[idx] - (ay[idx] * sp).sum(1)
    den = tot_aa[idx] - (aa[idx] * sp).sum(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        beta = np.where(den > 0, num / den, 0.0)
    return beta, num, den


def _row_spearman(a: np.ndarray, b: np.ndarray, mask: np.ndarray | None = None, min_n: int = CORR_MIN_PAIRS):
    """逐行秩相关: 只在两者都有效 (且 mask 为真) 的分钟上取秩 (并列取平均秩), 再算线性相关。"""
    m = np.isfinite(a) & np.isfinite(b)
    if mask is not None:
        m &= mask
    ra = pd.DataFrame(np.where(m, a, np.nan)).rank(axis=1).to_numpy()
    rb = pd.DataFrame(np.where(m, b, np.nan)).rank(axis=1).to_numpy()
    return _row_corr(ra, rb, min_n=min_n)


def _row_corr(a: np.ndarray, b: np.ndarray, mask: np.ndarray | None = None, min_n: int = CORR_MIN_PAIRS):
    m = np.isfinite(a) & np.isfinite(b)
    if mask is not None:
        m &= mask
    n = m.sum(1)
    a0, b0 = np.where(m, a, 0.0), np.where(m, b, 0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        ma, mb = a0.sum(1) / n, b0.sum(1) / n
        da, db = np.where(m, a - ma[:, None], 0.0), np.where(m, b - mb[:, None], 0.0)
        cov = (da * db).sum(1)
        va, vb = (da * da).sum(1), (db * db).sum(1)
        out = cov / np.sqrt(va * vb)
    out[(n < min_n) | ~(va > 0) | ~(vb > 0)] = np.nan
    return out


# ═════════════════════════ 单日计算 ═════════════════════════

def _day_panel(df: pd.DataFrame):
    """长表 → (codes, 面板 dict)。只保留恰好 240 根、分钟网格一致、全天有成交且价格有效的股票。"""
    df = df.sort_values(["secu_code", "datetime"], kind="stable")
    cnt = df.groupby("secu_code", sort=False).size()
    full = cnt.index[cnt.values == N_MINUTES]
    df = df[df["secu_code"].isin(full)]
    if df.empty:
        return None
    codes = df["secu_code"].to_numpy()[::N_MINUTES]
    S = codes.size
    times = df["datetime"].to_numpy().reshape(S, N_MINUTES)
    # 参考分钟网格 = 前几只股票里与全体重合度最高的那一行 (个别股票分钟戳异常不拖累整天)
    probe = range(min(S, 5))
    ref = times[max(probe, key=lambda i: int((times == times[i]).all(1).sum()))]
    same = (times == ref[None, :]).all(1)
    P = {k: df[k].to_numpy(dtype=float).reshape(S, N_MINUTES) for k in
         ("open", "close", "volume", "total_turnover", "num_trades")}
    ok = same & (P["volume"].sum(1) > 0) & (P["close"] > 0).all(1) & (P["open"][:, 0] > 0)
    for k in P:
        P[k] = P[k][ok]
    return codes[ok], P


def compute_day(df: pd.DataFrame, day: pd.Timestamp, prev_close: pd.Series | None = None,
                minute_state: bool = False) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """单个交易日全市场 → (每只股票一行: 14 个因子原始值 + fma_ 对照 + 诊断列, 逐分钟状态 | None)。

    prev_close: 当日前收盘价 (index = secu_code); 缺失的股票首分钟退回开盘价口径。
    minute_state: True 时另返回长表 (secu_code, k, r, disp, disp_fma, h80), 供 SPEC §10 L2 扩展复用。
    """
    import warnings
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)        # 全缺失行的 nanmean / nanstd 属预期
        return _compute_day(df, day, prev_close, minute_state)


def _csad_group(r: np.ndarray):
    """CSAD 分组 OLS (早盘 / 后续): 返回 (早盘 R², β2_aft − β2_mor, CSAD, r_m)。"""
    r_m = r.mean(axis=0)
    csad = np.abs(r - r_m[None, :])
    res = {}
    for name, sl in (("mor", slice(0, MORNING_MINUTES)), ("aft", slice(MORNING_MINUTES, N_MINUTES))):
        am = np.abs(r_m[sl])
        Xc = np.column_stack([np.ones(am.size), am, CSAD_R2_SCALE * am * am])
        Yc = csad[:, sl]
        coef, *_ = np.linalg.lstsq(Xc, Yc.T, rcond=None)          # (3, S)
        fit = (Xc @ coef).T
        ssr = ((Yc - fit) ** 2).sum(1)
        sst = ((Yc - Yc.mean(1, keepdims=True)) ** 2).sum(1)
        res[name] = (np.where(sst > 0, 1 - ssr / sst, np.nan), coef[2])
    return res["mor"][0], res["aft"][1] - res["mor"][1], csad, r_m


def _dispersion_block(csad, r_m, r, V, A, NT, e20, e80, day, out: dict, prefix: str, diag: bool) -> np.ndarray:
    """稀疏回归 → 分歧分钟三因子 + 分歧命中四因子, 写入 out[prefix + 字段]; 返回 γ。"""
    S, T = csad.shape
    gamma, _, n_iter = splice_batched(csad, np.abs(r_m))
    disp = gamma > 0
    nd = disp.sum(1)
    if diag:
        out["diag_n_disp"] = nd.astype(float)
        out["diag_n_cons"] = (gamma < 0).sum(1).astype(float)
        out["diag_splice_iter"] = n_iter.astype(float)
    nt_mean = NT.mean(1)
    nt_d = np.where(disp, NT, np.nan)
    std_nt = np.where(nd >= STD_MIN_N, np.nanstd(np.where(nd[:, None] >= STD_MIN_N, nt_d, 0.0), axis=1, ddof=1), np.nan)
    stdnum = np.where((nt_mean > 0) & (nd >= STD_MIN_N), std_nt / nt_mean, np.nan)
    vwap = np.where(V > 0, A / V, np.nan)
    vw_all = np.nanmean(vwap, axis=1)
    vw_d = np.nanmean(np.where(disp, vwap, np.nan), axis=1)
    out[prefix + "sr_dispersion_stdnumtrades"] = stdnum if day >= NUM_TRADES_START else np.full(S, np.nan)
    out[prefix + "sr_dispersion_mean_vwap"] = np.where(vw_all > 0, vw_d / vw_all, np.nan)
    out[prefix + "sr_dispersion_volume_absret_corr"] = _row_corr(V, np.abs(r), mask=disp)           # 主口径: 线性相关 (SPEC 0.3.0 §4.4⑩)
    out[prefix + "sr_dispersion_volume_absret_corr_spearman"] = _row_spearman(V, np.abs(r), mask=disp)

    fut = np.zeros_like(disp)
    for k in range(1, ONSET_HORIZON + 1):
        fut[:, : T - k] |= disp[:, k:]
    t_idx = np.arange(T)
    A_ = (gamma <= 0) & (t_idx[None, :] >= 1) & (t_idx[None, :] <= T - 1 - ONSET_HORIZON)
    A_ &= np.isfinite(e20) & np.isfinite(e80)
    H, L = e80 > 0, e20 < 0
    cnt = {}
    for gname, gmask in (("H", H), ("notH", ~H), ("L", L), ("notL", ~L)):
        m = A_ & gmask
        cnt[gname] = (m.sum(1).astype(float), (m & fut).sum(1).astype(float))
    if diag:
        for gname in cnt:
            out[f"diag_n_{gname}"], out[f"diag_h_{gname}"] = cnt[gname]

    def _pseudo(n, h):
        return (h + PSEUDO_HIT) / (n + PSEUDO_N)

    out[prefix + "highvol_onset"] = np.log(_pseudo(*cnt["notH"]) / _pseudo(*cnt["H"]))
    out[prefix + "lowvol_onset"] = np.log(_pseudo(*cnt["notL"]) / _pseudo(*cnt["L"]))
    post = {}
    for gname, (n, h) in cnt.items():
        post[gname], stats = bayes_posterior(n, h)
        if diag:
            for key, val in stats.items():
                out[f"dday_{key}_{gname}"] = np.full(S, val)
    gate_h = (cnt["H"][0] >= BAYES_MIN_N_EVENT) & (cnt["notH"][0] >= BAYES_MIN_N_CONTROL)
    gate_l = (cnt["L"][0] >= BAYES_MIN_N_EVENT) & (cnt["notL"][0] >= BAYES_MIN_N_CONTROL)
    out[prefix + "bayes_highvol_onset"] = np.where(gate_h, np.log(post["notH"]) - np.log(post["H"]), np.nan)
    out[prefix + "bayes_lowvol_onset"] = np.where(gate_l, np.log(post["notL"]) - np.log(post["L"]), np.nan)
    return gamma


def bayes_posterior(n: np.ndarray, h: np.ndarray) -> tuple[np.ndarray, dict]:
    """SPEC §4.1.5 贝叶斯六步 ①-⑤: 当日截面 (只用 n>0 的股票) Beta 先验 → 每只股票的后验命中率。"""
    use = n > 0
    K = int(use.sum())
    sn, sh = n[use].sum(), h[use].sum()
    m = (sh + 0.5) / (sn + 1.0)
    rr = h[use] / n[use]
    s2 = (n[use] * (rr - m) ** 2).sum() / sn if sn > 0 else np.nan
    vnoise = m * (1 - m) * K / sn if sn > 0 else np.nan
    vb = max(s2 - vnoise, BAYES_VBETWEEN_FLOOR) if np.isfinite(s2) else np.nan
    kappa = float(np.clip(m * (1 - m) / vb - 1.0, *BAYES_KAPPA_CLIP)) if np.isfinite(vb) else np.nan
    al, be = m * kappa, (1 - m) * kappa
    return (h + al) / (n + al + be), {"m": m, "s2": s2, "vnoise": vnoise, "kappa": kappa}


def _compute_day(df: pd.DataFrame, day: pd.Timestamp, prev_close: pd.Series | None, minute_state: bool):
    panel = _day_panel(df)
    if panel is None:
        return None, None
    codes, P = panel
    S = codes.size
    if S < 50:
        return None, None
    O, C, V, A, NT = P["open"], P["close"], P["volume"], P["total_turnover"], P["num_trades"]
    T = N_MINUTES
    r_a = np.empty_like(C)
    r_a[:, 0] = C[:, 0] / O[:, 0] - 1.0                   # 开盘价口径 (SPEC §4.4① A)
    r_a[:, 1:] = C[:, 1:] / C[:, :-1] - 1.0
    pc = prev_close.reindex(codes).to_numpy(dtype=float) if prev_close is not None else np.full(S, np.nan)
    pc_ok = np.isfinite(pc) & (pc > 0)
    r_b = r_a.copy()
    r_b[pc_ok, 0] = C[pc_ok, 0] / pc[pc_ok] - 1.0          # 含隔夜跳空 (SPEC §4.4① B); 昨收缺失退回 A
    r, r_alt = (r_b, r_a) if FIRST_MINUTE_MAIN == "B" else (r_a, r_b)
    vrel = V / V.mean(axis=1, keepdims=True)
    out = {"secu_code": codes, "diag_prev_close_missing": (~pc_ok).astype(float)}

    # ① 分位数回归 (t = 2…240; 首分钟收益不入样本, 两种首分钟口径结果相同)
    ones = np.ones((S, T - 1))
    d_open = np.zeros(T); d_open[:OPEN_DUMMY_MINUTES] = 1
    d_close = np.zeros(T); d_close[T - CLOSE_DUMMY_MINUTES:] = 1
    Xq = np.stack([ones, r[:, 1:], vrel[:, :-1],
                   np.broadcast_to(d_open[1:], (S, T - 1)), np.broadcast_to(d_close[1:], (S, T - 1))], axis=2)
    Yq = vrel[:, 1:]
    eps = {}
    qr_ok = np.ones(S, bool)
    for qv in QR_QUANTILES:
        _, res, okq = qr_batched(Xq, Yq, qv)
        eps[qv] = np.concatenate([np.full((S, 1), np.nan), res], axis=1)
        qr_ok &= okq
    e20, e80 = eps[0.2], eps[0.8]
    e20[~qr_ok] = np.nan
    e80[~qr_ok] = np.nan
    out["vr_quantile_resid_corr"] = _row_corr(e20, e80)                # 主口径: 线性相关 (SPEC 0.3.0 §4.4⑩)
    out["vr_q80_ret_corr"] = _row_corr(e80, r)
    out["vr_quantile_resid_corr_spearman"] = _row_spearman(e20, e80)   # 对照: 秩相关
    out["vr_q80_ret_corr_spearman"] = _row_spearman(e80, r)
    out["diag_qr_ok"] = qr_ok.astype(float)
    out["diag_corr_vol_eps20"] = _row_corr(V, e20)
    out["diag_corr_vol_eps80"] = _row_corr(V, e80)
    out["diag_rcorr_vol_eps20"] = _row_spearman(V, e20)
    out["diag_rcorr_vol_eps80"] = _row_spearman(V, e80)
    if DIAG_MID_QR_WINDOW[0] <= day <= DIAG_MID_QR_WINDOW[1]:
        _, res50, ok50 = qr_batched(Xq, Yq, 0.5)
        e50 = np.concatenate([np.full((S, 1), np.nan), res50], axis=1)
        e50[~ok50] = np.nan
        out["diag_corr_vol_eps50"] = _row_corr(V, e50)
        out["diag_rcorr_vol_eps50"] = _row_spearman(V, e50)
    else:
        out["diag_corr_vol_eps50"] = np.full(S, np.nan)
        out["diag_rcorr_vol_eps50"] = np.full(S, np.nan)

    # ② CSAD 分组回归 (主口径 + 另一首分钟口径)
    out["lr_score_mor"], out["lr_beta2_aft_minus_mor"], csad, r_m = _csad_group(r)
    out["fma_lr_score_mor"], out["fma_lr_beta2_aft_minus_mor"], csad_alt, r_m_alt = _csad_group(r_alt)

    # ③④ 稀疏回归 → 分歧分钟 / 分歧命中 (主口径带诊断; 另一口径只出 fma_ 因子列)
    gamma = _dispersion_block(csad, r_m, r, V, A, NT, e20, e80, day, out, prefix="", diag=True)
    gamma_alt = _dispersion_block(csad_alt, r_m_alt, r_alt, V, A, NT, e20, e80, day, out, prefix="fma_", diag=False)

    res = pd.DataFrame(out)
    res.insert(1, "date", day)
    num_cols = res.columns.drop(["secu_code", "date"])
    res[num_cols] = res[num_cols].astype("float64").replace([np.inf, -np.inf], np.nan)

    ms = None
    if minute_state:
        h80 = np.where(np.isfinite(e80), (e80 > 0).astype(np.int8), np.int8(-1)).astype(np.int8)
        ms = pd.DataFrame({
            "secu_code": np.repeat(codes, T),
            "k": np.tile(np.arange(T, dtype=np.int16), S),
            "r": r.astype(np.float32).ravel(),                         # 主口径分钟收益 (首分钟含隔夜跳空)
            "disp": np.sign(gamma).astype(np.int8).ravel(),             # 主口径分歧状态: 1 分歧 / −1 收敛 / 0 线性
            "disp_fma": np.sign(gamma_alt).astype(np.int8).ravel(),     # 首分钟开盘价口径下的分歧状态
            "h80": h80.ravel(),                                         # 原文放量: 1 = ε80>0, 0 = 否, −1 = 回归无解
        })
        ms.insert(1, "date", day)
    return res, ms


# ═════════════════════════ 读 raw / 日级缓存 ═════════════════════════

def _project_root() -> Path:
    p = Path(__file__).resolve()
    for cand in p.parents:
        if (cand / "CLAUDE.md").exists() and (cand / ".data").exists():
            return cand
    return Path.cwd()


def stage_dir(project_root: Path | None = None) -> Path:
    from quant_core.runtime.paths import misc_cache_root
    d = misc_cache_root() / "panyue_matrix_xyhf10_minute_anomaly" / STAGE_VERSION
    d.mkdir(parents=True, exist_ok=True)
    return d


def minute_state_dir() -> Path:
    """逐分钟状态 (2021-07 起): <日级缓存同级>/<版本>_minute/<日期>.parquet, 列 secu_code date k r disp disp_fma h80。"""
    d = stage_dir().parent / f"{STAGE_VERSION}_minute"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _prev_close_year(year: int) -> pd.DataFrame:
    """当年前收盘价面板 (日期 × 代码), 列名转成 1m raw 的代码格式 (000001.SZ)。"""
    from quant_core.matrix import MatrixAdapter
    pc = MatrixAdapter().load_panel(PREV_CLOSE_MATRIX, start=f"{year}-01-01", end=f"{year}-12-31")
    pc.index = pd.to_datetime(pc.index).normalize()
    pc.columns = (pd.Index(pc.columns).str.replace(".XSHE", ".SZ", regex=False)
                  .str.replace(".XSHG", ".SH", regex=False).str.replace(".BJSE", ".BJ", regex=False))
    return pc


def _mem_level() -> int:
    """macOS kern.memorystatus_level (0-100, <20 危险); 取不到返回 100。"""
    try:
        import subprocess
        return int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True, timeout=5).stdout.strip())
    except Exception:
        return 100


def _wait_for_memory(min_level: int, tag: str) -> None:
    waited = 0
    while _mem_level() < min_level:
        if waited % 300 == 0:
            print(f"  [{tag}] 内存余量 {_mem_level()} < {min_level}, 暂停等待 ...", flush=True)
        time.sleep(30)
        waited += 30


def sort_year_by_time(year: int, root: Path) -> Path:
    """年文件 → 按时间重排的临时 parquet (DuckDB 外排序, 限内存可溢出到磁盘; 行组 50 万行 ≈ 半天)。

    为什么要重排: 2017-2020 年文件按股票代码排序, 每个行组都横跨全年; 2021 年起也有少数
    横跨全年的回补行组。按行组统计量取「某一天」等于每天读一遍整年 (2026-11-18 因此 OOM)。
    (DuckDB 1.5.5 的 PARTITION_BY 写出在该体量下报内部错误, 故改为排序后单文件。)
    """
    import duckdb

    src = root / _RAW_1M / f"{year}.parquet"
    out_dir = stage_dir(root).parent / "raw_sorted"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{year}.parquet"
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    tmp = out.with_suffix(".parquet.tmp")
    spill = out_dir / f"_duckdb_tmp_{year}"
    spill.mkdir(exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{os.environ.get('XYHF10_DUCKDB_MEM', '2GB')}'")
    con.execute(f"SET threads={int(os.environ.get('XYHF10_DUCKDB_THREADS', '4'))}")
    con.execute(f"SET temp_directory='{spill}'")
    cols = ", ".join(_RAW_COLS)
    t0 = time.time()
    con.execute(
        f"COPY (SELECT {cols} FROM read_parquet('{src}') WHERE datetime >= TIMESTAMP '{_BUILD_START:%Y-%m-%d}' "
        f"ORDER BY datetime) TO '{tmp}' (FORMAT PARQUET, ROW_GROUP_SIZE 500000, COMPRESSION ZSTD)"
    )
    con.close()
    os.replace(tmp, out)
    import shutil
    shutil.rmtree(spill, ignore_errors=True)
    print(f"  {year}: 按时间重排完成 {time.time() - t0:.0f}s → {out}", flush=True)
    return out


def _year_day_rowgroups(path: Path) -> dict[pd.Timestamp, list[int]]:
    pf = pq.ParquetFile(path)
    ci = pf.schema_arrow.get_field_index("datetime")
    out: dict[pd.Timestamp, list[int]] = {}
    for i in range(pf.metadata.num_row_groups):
        st = pf.metadata.row_group(i).column(ci).statistics
        lo, hi = pd.Timestamp(st.min).normalize(), pd.Timestamp(st.max).normalize()
        for d in pd.date_range(lo, hi, freq="D"):
            out.setdefault(d, []).append(i)
    return out


def _unstaged_days(year: int, root: Path, sdir: Path) -> list[pd.Timestamp]:
    """raw 年文件里出现过、但还没有日级缓存的交易日 (DuckDB 只扫日期列, 内存很小)。"""
    import duckdb

    src = root / _RAW_1M / f"{year}.parquet"
    con = duckdb.connect()
    con.execute("SET memory_limit='512MB'; SET threads=2")
    days = con.execute(
        f"SELECT DISTINCT CAST(datetime AS DATE) FROM read_parquet('{src}') "
        f"WHERE datetime >= TIMESTAMP '{_BUILD_START:%Y-%m-%d}'").fetchall()
    con.close()
    have = {p.stem for p in sdir.glob("*.parquet")}
    return sorted(pd.Timestamp(d[0]) for d in days if f"{pd.Timestamp(d[0]):%Y-%m-%d}" not in have)


def stage_year(year: int, root: Path, days: list[pd.Timestamp] | None = None, force: bool = False,
               min_mem_level: int = 25, keep_split: bool = False) -> dict:
    """计算并缓存某年的日级结果 (已有缓存的日子跳过)。"""
    sdir = stage_dir(root)
    stat = {"year": year, "computed": 0, "skipped": 0, "empty": 0, "seconds": 0.0}
    t0 = time.time()
    want_days = None if days is None else {pd.Timestamp(d).normalize() for d in days}
    if want_days is None and not force:
        missing = _unstaged_days(year, root, sdir)
        if not missing:
            stat["skipped"] = -1                      # 全年已有缓存, 不必重排
            stat["seconds"] = round(time.time() - t0, 1)
            return stat
    _wait_for_memory(min_mem_level, f"{year} 重排")
    sorted_path = sort_year_by_time(year, root)
    rg_map = _year_day_rowgroups(sorted_path)
    max_rg = max(len(v) for v in rg_map.values())
    if max_rg > 6:
        raise RuntimeError(f"{sorted_path} 单日跨 {max_rg} 个行组, 重排未生效, 拒绝逐日读取")
    pf = pq.ParquetFile(sorted_path)
    pcs = _prev_close_year(year)
    msdir = minute_state_dir()
    for d in sorted(rg_map):
        if d < _BUILD_START or (want_days is not None and d not in want_days):
            continue
        fp = sdir / f"{d:%Y-%m-%d}.parquet"
        if fp.exists() and not force:
            stat["skipped"] += 1
            continue
        _wait_for_memory(min_mem_level, f"{d:%Y-%m-%d}")
        df = pf.read_row_groups(rg_map[d], columns=_RAW_COLS).to_pandas()
        df["datetime"] = pd.to_datetime(df["datetime"]).astype("datetime64[ns]")
        df = df[df["datetime"].dt.normalize() == d]
        want_ms = d >= MINUTE_STATE_START
        res, ms = (compute_day(df, d, pcs.loc[d] if d in pcs.index else None, minute_state=want_ms)
                   if not df.empty else (None, None))
        if res is None:
            stat["empty"] += 1
            continue
        if ms is not None:                                  # 先落逐分钟状态, 日级缓存最后落 (日级文件存在 = 当日完成)
            mfp = msdir / f"{d:%Y-%m-%d}.parquet"
            mtmp = mfp.with_suffix(".parquet.tmp")
            pq.write_table(pa.Table.from_pandas(ms, preserve_index=False), mtmp, compression="zstd")
            os.replace(mtmp, mfp)
        tmp = fp.with_suffix(".parquet.tmp")
        pq.write_table(pa.Table.from_pandas(res, preserve_index=False), tmp, compression="zstd")
        os.replace(tmp, fp)
        stat["computed"] += 1
    if not keep_split and want_days is None:
        sorted_path.unlink(missing_ok=True)
    stat["seconds"] = round(time.time() - t0, 1)
    return stat


def stage_years(years: list[int], workers: int = 1, root: Path | None = None, force: bool = False) -> list[dict]:
    root = root or _project_root()
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    if workers <= 1:
        return [stage_year(y, root, force=force) for y in years]
    import multiprocessing as mp
    stats = []
    # spawn: macOS 上 fork 与 numpy 底层线性代数库冲突会让子进程无声退出 (2026-11-18 实测)
    with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn")) as ex:
        futs = {ex.submit(stage_year, y, root, None, force): y for y in years}
        for f in as_completed(futs):
            stats.append(f.result())
            print(json.dumps(stats[-1], ensure_ascii=False), flush=True)
    return stats


# ═════════════════════════ matrix 类 ═════════════════════════

_KNOWN_LIMITS = (
    "上游 1m raw 2010-2025 为历史分钟包转译段, 与真米筐逐分钟成交量完全相等 57%-68%、相关 0.994-0.999 (边界成交归属差异), 2026 起为真米筐",
    "sr_dispersion_stdnumtrades: 米筐成交笔数 2021-06-25 起才有, 此前整列缺失 (不是 0)",
    "只保留当日恰好 240 根、全天有成交、价格有效的股票; 停牌 / 分钟线残缺的股票-日缺失",
    "多产出类: 14 个产出 (11 个原文因子 + 3 个秩相关对照) 一次构建同落; 逐日结果先缓存于 .data/cache/panyue_matrix_xyhf10_minute_anomaly/<版本>/<日期>.parquet, 改算法须升 STAGE_VERSION",
    "首分钟收益口径 (v3 起): 分组回归恒用含隔夜跳空口径; 分歧类 / 分歧命中类按 DISPERSION_FIRST_MINUTE 取主列或开盘价口径 (fma_) 列, 装配时切换不需重算",
    "因子层再做 10 日均值; 本类是单日原始值",
)

_DERIV = {
    "vr_quantile_resid_corr": "线性相关 Corr_t(ε20, ε80), ε^q = V_rel − 条件分位数回归拟合值 (q=0.2/0.8, 自变量 [1, r, V_rel_{t−1}, 开盘30分钟, 收盘30分钟])",
    "vr_q80_ret_corr": "线性相关 Corr_t(ε80, r_t), r 为有符号分钟收益",
    "vr_quantile_resid_corr_spearman": "对照: 秩相关 Corr_t(ε20, ε80) (SPEC §4.4⑩)",
    "vr_q80_ret_corr_spearman": "对照: 秩相关 Corr_t(ε80, r_t) (SPEC §4.4⑩)",
    "sr_dispersion_volume_absret_corr_spearman": "对照: 分歧分钟内秩相关 Corr(成交量, |r|) (SPEC §4.4⑩)",
    "lr_score_mor": "早盘 (09:31-10:00) CSAD 回归 |r_i − r_m| ~ [1, |r_m|, 100 r_m²] 的 R²; 首分钟收益含隔夜跳空 (C₁/昨收−1, SPEC §4.4①)",
    "lr_beta2_aft_minus_mor": "β2(10:01-15:00) − β2(09:31-10:00), CSAD 回归二次项系数之差; 首分钟收益含隔夜跳空",
    "sr_dispersion_stdnumtrades": "Std(分歧分钟成交笔数, ddof=1) / 全天平均成交笔数; 分歧分钟 = 稀疏回归 γ>0",
    "sr_dispersion_mean_vwap": "分歧分钟平均 VWAP / 全天平均 VWAP (只用有成交分钟)",
    "sr_dispersion_volume_absret_corr": "分歧分钟内线性相关 Corr(成交量, |r|)",
    "highvol_onset": "log[((h_¬H+0.5)/(n_¬H+1)) / ((h_H+0.5)/(n_H+1))], H = ε80>0, 命中 = 未来 5 分钟内出现分歧",
    "lowvol_onset": "log[((h_¬L+0.5)/(n_¬L+1)) / ((h_L+0.5)/(n_L+1))], L = ε20<0",
    "bayes_highvol_onset": "log p̃_¬H − log p̃_H, p̃ = 当日截面 Beta 先验 (κ ∈ [5,200]) 收缩后的分歧命中率; n_H≥3 且 n_¬H≥5",
    "bayes_lowvol_onset": "log p̃_¬L − log p̃_L (缩量镜像); n_L≥3 且 n_¬L≥5",
}


def _out(matrix_name: str) -> MatrixOutput:
    field = matrix_name[len(_PREFIX):]
    return MatrixOutput(
        matrix_name=matrix_name,
        md_overrides={
            "transform_desc": f"OTV (ann==biz=date); 米筐 1m 逐股逐日计算 → {field} 单日原始值",
            "derivation": _DERIV[field],
            "raw_path": _RAW_1M,
            "extract_snippet": f"compute_day() → {field}; SPEC factor/panyue/xy_hf10_anomaly_dispersion §4.1",
        },
    )


class Xyhf10MinuteAnomalyMatrix(BaseMatrix):
    """兴业高频十 · 11 个日频原始值 (分位数回归残差 / CSAD / 稀疏回归分歧 / 分歧命中)。"""

    matrix_name = "xyhf10_cn_eq_stock_anomaly_1d_vr_quantile_resid_corr"
    matrix_class = "factor"
    source = "xyhf10"
    author = "panyue"
    owner_code = "XYHF10_MINUTE_ANOMALY"
    rebuild_hint = (
        ".venv/bin/python3 matrix/derived/xyhf10_minute_anomaly.py stage --years <年份...> --workers 4 "
        "&& .venv/bin/python3 -m quant_core.matrix build xyhf10_cn_eq_stock_anomaly_1d_vr_quantile_resid_corr"
    )
    matrix_source = "ricequant.cn_cs_quote_1m (1 分钟行情, 逐股逐日回归)"
    transform_desc = "OTV (ann==biz=date); 米筐 1m 逐股逐日 → 兴业高频十 11 个日频原始值 + 3 个秩相关对照"
    derivation = _DERIV["vr_quantile_resid_corr"]
    scope = "A 股全市场 (当日分钟线完整且有成交)"
    adjusted = "不复权 (日内统计不受复权影响)"
    frequency = "1d"
    known_limitations = _KNOWN_LIMITS
    dependencies = (
        MatrixDependency(ref=_RAW_1M, ref_type="raw", fields=tuple(_RAW_COLS)),
        MatrixDependency(ref="ricequant_cn_eq_stock_quote_1d_prev_close", ref_type="matrix"),
    )
    # 必须显式内联字面量产出名: AST 分派 / 契约投影只认字面量
    outputs = (
        _out("xyhf10_cn_eq_stock_anomaly_1d_vr_quantile_resid_corr"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_vr_q80_ret_corr"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_lr_score_mor"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_lr_beta2_aft_minus_mor"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_stdnumtrades"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_mean_vwap"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_volume_absret_corr"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_highvol_onset"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_lowvol_onset"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_bayes_highvol_onset"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_bayes_lowvol_onset"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_vr_quantile_resid_corr_spearman"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_vr_q80_ret_corr_spearman"),
        _out("xyhf10_cn_eq_stock_anomaly_1d_sr_dispersion_volume_absret_corr_spearman"),
    )

    def build(self, ctx):
        from quant_core.matrix.form_handlers.otv_handler import OTVHandler

        root = Path(ctx.project_root)
        raw_dir = root / _RAW_1M
        years = sorted(int(p.stem) for p in raw_dir.glob("*.parquet") if p.stem.isdigit())
        since = ctx.since if ctx.since is not None else _BUILD_START
        years = [y for y in years if y >= since.year]
        workers = int(os.environ.get("XYHF10_STAGE_WORKERS", "1"))
        for st in stage_years(years, workers=workers, root=root):
            if workers <= 1:
                print(json.dumps(st, ensure_ascii=False), flush=True)
        sdir = stage_dir(root)
        files = sorted(p for p in sdir.glob("*.parquet") if pd.Timestamp(p.stem) >= since)
        if not files:
            raise ValueError(f"日级缓存为空: {sdir}")
        # 分歧类 / 分歧命中类取哪个首分钟口径 (SPEC §4.4①, r2 对照后定): "A" → 读 fma_ 列装进主名
        src = {f: (f"fma_{f}" if DISPERSION_FIRST_MINUTE == "A" and f in DISPERSION_FIELDS else f) for f in FACTOR_FIELDS}
        long = pd.concat([pd.read_parquet(p, columns=["secu_code", "date", *src.values()]).rename(columns={v: k for k, v in src.items()})
                          for p in files], ignore_index=True)
        long.loc[long["date"] < NUM_TRADES_START, "sr_dispersion_stdnumtrades"] = np.nan
        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for f in FACTOR_FIELDS:
            sub = long[["date", "secu_code", f]].dropna(subset=[f])
            fitted = handler.fit(sub, {"date_col": "date", "ann_date_col": "date", "biz_date_col": "date",
                                       "symbol_col": "secu_code", "field": f})
            handler.validate(fitted)
            frames[f"{_PREFIX}{f}"] = fitted
        return frames


def _cli() -> None:
    ap = argparse.ArgumentParser(description="xyhf10 日级缓存预计算")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("stage")
    p.add_argument("--years", type=int, nargs="+", required=True)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--force", action="store_true")
    p.add_argument("--presort", action="store_true", help="先在主进程串行完成各年按时间重排, 再并行逐日计算 (控制内存峰值)")
    args = ap.parse_args()
    if args.cmd == "stage" and args.presort:
        root = _project_root()
        for y in args.years:
            _wait_for_memory(25, f"{y} 重排")
            sort_year_by_time(y, root)
    if args.cmd == "stage":
        stats = stage_years(args.years, workers=args.workers, force=args.force)
        if args.workers <= 1:
            for s in stats:
                print(json.dumps(s, ensure_ascii=False))


if __name__ == "__main__":
    _cli()
