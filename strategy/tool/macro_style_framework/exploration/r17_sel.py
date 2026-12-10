"""r17 的选因子方案 (SPEC.4.32 之三, A0–A8): 输入全市场的因子月度秩相关与头尾超额、各风格范围内的秩相关、滚动标签; 输出某月某方案入选的因子与带方向的权重。
全部只用已走完的持有期 (月末 t 用第 t−2 期及以前)。r17b (方案比较) 与 r17c (三档构造) 共用。"""
from __future__ import annotations

import numpy as np
import pandas as pd

NF = 40
IC = TOP = BOT = M6 = LAB = MODEL = RANK = UNIV = None
ICS: dict = {}
STY: list = []


def init(ic, top, bot, lab, ics, sty, model=None, rank=None, univ=None):
    """注入数据: ic/top/bot = 因子 × 月; lab = 滚动标签 (含 lab / sgn, 月 × 因子); ics = {风格: 范围内秩相关}。"""
    global IC, TOP, BOT, M6, LAB, ICS, STY, MODEL, RANK, UNIV
    RANK, UNIV = rank, univ                                                     # 因子月末排序分位 (因子 × 月 × 股票) 与股票范围 (月 × 股票), 去相似方案用
    IC, TOP, BOT, LAB, ICS, STY = ic, top, bot, lab, ics, list(sty)
    MODEL = np.zeros(IC.shape[0], dtype=bool) if model is None else np.asarray(model, dtype=bool)   # 模型类因子 (神经网络等模型输出的打分)
    with np.errstate(invalid="ignore"):
        M6 = np.full_like(IC, np.nan)                                            # 之前 6 个月的秩相关均值 (不含当月)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for u in range(6, IC.shape[1]):
                M6[:, u] = np.nanmean(IC[:, u - 6:u], axis=1)


def win(M, t, w):
    return M[:, t - 2 - w + 1: t - 1]                                            # 第 t−w−1 至 t−2 期


def tstat(M, t, w=60, minv=48):
    x = win(M, t, w); cnt = (~np.isnan(x)).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        ts = np.nanmean(x, axis=1) / np.nanstd(x, axis=1, ddof=1) * np.sqrt(cnt)
    ts[cnt < minv] = np.nan
    return ts


def top_n(score, eligible, k=NF):
    c = np.flatnonzero(eligible & ~np.isnan(score))
    return c[np.argsort(-score[c], kind="stable")][:k]


def sel_A0(t, M=None, cand=None, k=NF):
    ts = tstat(IC if M is None else M, t); el = np.abs(np.nan_to_num(ts)) >= 2
    if cand is not None:
        el &= cand
    f = top_n(np.abs(ts), el, k)
    return f, ts[f]


def sel_A2(t):
    ts = tstat(IC, t); x = win(IC, t, 60); d = np.sign(np.nan_to_num(ts))[:, None] * np.nan_to_num(x)
    cum = np.cumsum(d, axis=1); peak = np.maximum.accumulate(np.maximum(cum, 0), axis=1)
    with np.errstate(invalid="ignore"):
        mdd = np.maximum((peak - cum).max(axis=1), np.nanstd(x, axis=1))        # 回撤下限取一个月的波动, 防止除以零
    f = top_n(cum[:, -1] / mdd, np.abs(np.nan_to_num(ts)) >= 2)
    return f, ts[f]


def sel_A3(t):
    t12, t36, t60 = tstat(IC, t, 12, 10), tstat(IC, t, 36, 30), tstat(IC, t, 60, 48)
    el = ~np.isnan(t12) & ~np.isnan(t36) & ~np.isnan(t60) & (np.sign(t12) == np.sign(t60)) & (np.sign(t36) == np.sign(t60))
    sc = np.full(len(t60), np.nan)
    if el.sum():
        sc[el] = sum(pd.Series(np.abs(x[el])).rank().values for x in (t12, t36, t60))
    f = top_n(sc, el)
    return f, ((t12 + t36 + t60) / 3)[f]


def sel_A4(t):
    ts = tstat(IC, t); d = np.sign(np.nan_to_num(ts))
    x6, x12 = win(IC, t, 6), win(IC, t, 12)
    with np.errstate(invalid="ignore", divide="ignore"):
        m6 = d * np.nanmean(x6, axis=1); ir12 = d * np.nanmean(x12, axis=1) / np.nanstd(x12, axis=1, ddof=1)
        hist_s, hist_i = d[:, None] * M6[:, 6:t - 1], d[:, None] * IC[:, 6:t - 1]
        st = (hist_s > 0) & ~np.isnan(hist_i); pf = ((hist_i < 0) & st).sum(axis=1) / np.maximum(st.sum(axis=1), 1)
    pf[st.sum(axis=1) < 24] = np.nan
    el = ~np.isnan(ts) & (m6 > 0) & (ir12 > 0) & ~np.isnan(pf)
    if el.sum() > 5:
        el &= pf <= np.nanquantile(pf[el], 0.8)                                  # 剔除失效概率最高的 20%
    sc = np.full(len(ts), np.nan)
    if el.sum():
        sc[el] = pd.Series(m6[el]).rank().values + pd.Series(ir12[el]).rank().values
    f = top_n(sc, el)
    return f, d[f]                                                               # 等权 (按方向)


def sel_A5(t):
    ts = tstat(IC, t); d = np.sign(np.nan_to_num(ts)); x = win(IC, t, 60)
    with np.errstate(invalid="ignore"):
        m12 = np.nanmean(win(IC, t, 12), axis=1)
        wr = ((d[:, None] * x) > 0).sum(axis=1) / np.maximum((~np.isnan(x)).sum(axis=1), 1)
    el = (np.abs(np.nan_to_num(ts)) >= 2) & (np.sign(m12) == d) & (wr >= 0.55)
    f = top_n(np.abs(ts), el)
    return f, ts[f]


def sel_A6(t):
    tt, tb = tstat(TOP, t), tstat(BOT, t)
    best = np.fmax(tt, tb); sgn = np.where(np.nan_to_num(tt, nan=-np.inf) >= np.nan_to_num(tb, nan=-np.inf), 1.0, -1.0)
    f = top_n(best, np.nan_to_num(best) >= 2)
    return f, (best * sgn)[f]


def a7_pure(M, t, cand=None, k=NF):
    """最大化信息比率配权 (不依赖模块里注入的数据): M = 因子 × 月 的秩相关; 取 60 个月 t 值绝对值最大的 k 个, 权重 = 收缩后的协方差逆 × 均值。"""
    ts = tstat(M, t); el = np.abs(np.nan_to_num(ts)) >= 2
    if cand is not None:
        el &= cand
    f = top_n(np.abs(ts), el, k); ts = ts[f]
    if len(f) < 3:
        return f, ts
    x = pd.DataFrame((np.sign(ts)[:, None] * win(M, t, 60)[f]).T)
    mu = x.mean().values; S = x.cov().values; S = np.nan_to_num(S)
    S = 0.5 * S + 0.5 * np.diag(np.diag(S))
    try:
        w = np.maximum(np.linalg.solve(S, mu), 0)
    except np.linalg.LinAlgError:
        w = np.abs(ts)
    if w.sum() <= 0:
        w = np.abs(ts)
    return f, w * np.sign(ts)


def sel_A7(t, cand=None):
    return a7_pure(IC, t, cand)

def sel_dedup(t, thr, weight="t", k=NF):
    """按相关性贪婪去相似 (SPEC.4.32 之三的补充): 候选按 t 值绝对值从大到小考察, 与已入选任一因子在当月全市场截面上的
    排序相关 (绝对值) 超过 thr 就跳过, 凑满 k 个为止。weight: "t" = 按 t 值配权; "ir" = 最大化信息比率配权。"""
    ts = tstat(IC, t)
    cand = np.flatnonzero(np.abs(np.nan_to_num(ts)) >= 2)
    cand = cand[np.argsort(-np.abs(ts[cand]), kind="stable")]
    X = RANK[cand, t][:, UNIV[t]].astype(np.float32)
    live = ~np.isnan(X).all(axis=1)                                              # 当月没有数值的因子无法算相关, 排在最后且不参与去相似
    Xf = np.where(np.isnan(X), 0.5, X) - 0.5
    with np.errstate(invalid="ignore", divide="ignore"):
        Cm = np.abs(np.nan_to_num(np.corrcoef(Xf)))
    keep = []
    for i in range(len(cand)):
        if live[i] and keep and Cm[i, keep].max() > thr:
            continue
        keep.append(i)
        if len(keep) >= k:
            break
    f = cand[keep]
    if weight == "t" or len(f) < 3:
        return f, ts[f]
    x = pd.DataFrame((np.sign(ts[f])[:, None] * win(IC, t, 60)[f]).T)
    S = np.nan_to_num(x.cov().values); S = 0.5 * S + 0.5 * np.diag(np.diag(S))
    try:
        w = np.maximum(np.linalg.solve(S, x.mean().values), 0)
    except np.linalg.LinAlgError:
        w = np.abs(ts[f])
    if w.sum() <= 0:
        w = np.abs(ts[f])
    return f, w * np.sign(ts[f])

GLOBAL = {"A0 基线": sel_A0, "A2 秩相关+回撤": sel_A2, "A3 长短期综合": sel_A3, "A4 动量+失效概率": sel_A4, "A5 门槛交集": sel_A5, "A6 按多头端选": sel_A6, "A7 最大化信息比率加权": sel_A7,
          "A0 取 10 个": lambda t: sel_A0(t, k=10), "A0 取 20 个": lambda t: sel_A0(t, k=20),
          "A0 剔除模型类因子": lambda t: sel_A0(t, cand=~MODEL), "A7 剔除模型类因子": lambda t: sel_A7(t, cand=~MODEL),
          "A9 去相似 0.7 · t 值配权": lambda t: sel_dedup(t, 0.7), "A9 去相似 0.5 · t 值配权": lambda t: sel_dedup(t, 0.5), "A9 去相似 0.3 · t 值配权": lambda t: sel_dedup(t, 0.3),
          "A9 去相似 0.7 · 最大化信息比率": lambda t: sel_dedup(t, 0.7, "ir"), "A9 去相似 0.5 · 最大化信息比率": lambda t: sel_dedup(t, 0.5, "ir"), "A9 去相似 0.3 · 最大化信息比率": lambda t: sel_dedup(t, 0.3, "ir")}
SCHEMES = list(GLOBAL) + ["A1 范围内评估", "A8a 标签: 本风格正向", "A8b 标签: 残差型或其他风格"]


def select(name: str, t: int, k_style: int):
    """方案 name 在月末 t、第 k_style 个风格上入选的因子序号与带方向的权重。"""
    if name in GLOBAL:
        return GLOBAL[name](t)
    lab_t, sgn_t = LAB["lab"][t], LAB["sgn"][t]
    if name == "A1 范围内评估":
        return sel_A0(t, M=ICS[STY[k_style]])
    if name == "A8a 标签: 本风格正向":
        return sel_A0(t, cand=(lab_t == k_style) & (sgn_t > 0))
    if name == "A8b 标签: 残差型或其他风格":
        return sel_A0(t, cand=(lab_t == -1) | ((lab_t >= 0) & (lab_t != k_style)))
    raise KeyError(name)
