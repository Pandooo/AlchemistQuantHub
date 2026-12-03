"""按风险配权的几种方案 (总课题 SPEC.4.53)。输入都是协方差阵 S (资产 × 资产), 输出纯多头、合计为 1 的权重。只做数值求解, 不含任何数据读取。"""
from __future__ import annotations

import numpy as np
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.optimize import minimize
from scipy.spatial.distance import squareform


def _vol(S: np.ndarray) -> np.ndarray:
    return np.sqrt(np.clip(np.diag(S), 1e-16, None))


def equal(S: np.ndarray) -> np.ndarray:
    return np.ones(len(S)) / len(S)


def inv_vol(S: np.ndarray) -> np.ndarray:
    w = 1 / _vol(S)
    return w / w.sum()


def risk_budget(S: np.ndarray, b: np.ndarray | None = None) -> np.ndarray:
    """各资产对组合风险的贡献占比 = b (不给 = 相等, 即风险平价)。在相关系数空间里解 min ½yᵀCy − Σ bᵢ ln yᵢ, 再换回权重。"""
    n = len(S)
    if n == 1:
        return np.ones(1)
    b = np.ones(n) / n if b is None else np.asarray(b, dtype=float) / np.sum(b)
    v = _vol(S); C = S / np.outer(v, v)
    r = minimize(lambda y: 0.5 * y @ C @ y - b @ np.log(y), np.ones(n), jac=lambda y: C @ y - b / y, method="L-BFGS-B", bounds=[(1e-8, None)] * n)
    w = r.x / v
    return w / w.sum()


def min_var(S: np.ndarray, neff: float | None = None) -> np.ndarray:
    """方差最小; neff 给定时要求有效个数 1/Σw² 不低于 neff。"""
    n = len(S)
    if n == 1:
        return np.ones(1)
    Sn = S / np.mean(_vol(S)) ** 2
    cons = [{"type": "eq", "fun": lambda w: w.sum() - 1.0, "jac": lambda w: np.ones(n)}]
    if neff is not None and neff > 1:
        cons.append({"type": "ineq", "fun": lambda w: 1.0 / neff - (w ** 2).sum(), "jac": lambda w: -2 * w})
    r = minimize(lambda w: w @ Sn @ w, np.ones(n) / n, jac=lambda w: 2 * Sn @ w, method="SLSQP", bounds=[(0.0, 1.0)] * n, constraints=cons, options={"maxiter": 300, "ftol": 1e-12})
    w = np.clip(r.x, 0, None)
    return w / w.sum()


def max_div(S: np.ndarray) -> np.ndarray:
    """最大分散度: 在相关系数阵上求最小方差, 再除以波动率。"""
    v = _vol(S)
    w = min_var(S / np.outer(v, v)) / v
    return w / w.sum()


def hrp(S: np.ndarray) -> np.ndarray:
    """层次风险平价: 相关距离上单链聚类 → 按叶序排列 → 逐层二分, 两半按各自 (方差反比加权后的) 方差反比分配。"""
    n = len(S)
    if n <= 2:
        w = 1 / np.diag(S)
        return w / w.sum()
    v = _vol(S); C = S / np.outer(v, v)
    D = np.sqrt(np.clip((1 - C) / 2, 0, None)); np.fill_diagonal(D, 0.0)
    order = list(leaves_list(linkage(squareform(D, checks=False), "single")))
    w = np.ones(n); stack = [order]

    def cvar(ix):
        iv = 1 / np.diag(S)[ix]; iv = iv / iv.sum()
        return float(iv @ S[np.ix_(ix, ix)] @ iv)

    while stack:
        c = stack.pop()
        if len(c) <= 1:
            continue
        left, right = c[:len(c) // 2], c[len(c) // 2:]
        vl, vr = cvar(left), cvar(right); a = 1 - vl / (vl + vr)
        w[left] *= a; w[right] *= 1 - a; stack += [left, right]
    return w / w.sum()


def risk_contrib(S: np.ndarray, w: np.ndarray) -> np.ndarray:
    rc = w * (S @ w)
    return rc / rc.sum()
