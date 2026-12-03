"""风格动量倾斜的「崩盘斜率」与按波动收倾斜的单组合分析 (第五十五、五十六轮共用)。

analyse(R, name): R 为日收益 (前六列六风格, 最后一列基准)。风格动量倾斜 = 过去 12 个月相对基准最强 2 个 − 等权;
倾斜 63 日波动分组 (≥100 个月五组, 否则三组) 的次月崩盘 / 大涨频率与收益; 按波动收倾斜对同平均力度固定的增量 (只计配置换手费);
熊市 (基准过去 12 个月为负) 里对基准的上行 / 下行斜率。毛收益口径。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_lib as EV  # noqa: E402

EW = np.full(6, 1 / 6); LOOK, HIST, COST, Q = 63, 24, 0.003, 0.10
START = pd.Timestamp("2011-01-01")


def core(R: pd.DataFrame) -> dict:
    """倾斜、次月收益、倾斜波动等中间量 (analyse 与 panel 共用)。R: 日收益 (前六列为六风格, 最后一列为基准)。"""
    R = R.astype(float); days = R.index
    sig = days.to_series().groupby(days.to_period("M")).max()
    SIG = pd.DatetimeIndex(sig[sig.dt.to_period("M") < days[-1].to_period("M")].to_numpy()); POS = days.get_indexer(SIG); NK = len(SIG)
    A = R.to_numpy()
    # 月份有效: 六风格在该月都有非零波动且无缺失 (域内成分不足时组合为空)
    mon = days.to_period("M"); okm = {}
    for p_, g in R.groupby(mon):
        okm[p_] = bool(np.isfinite(g.to_numpy()).all() and (g.iloc[:, :6].std() > 0).all())
    okday = np.array([okm[p_] for p_ in mon])
    A = np.where(np.isfinite(A), A, 0.0)
    nav = np.cumprod(1 + A, axis=0); REL = nav[POS][:, :6] / nav[POS][:, [6]]
    HG = np.full((NK, 7), np.nan)
    for k in range(NK - 1):
        a, b = POS[k] + 2, POS[k + 1] + 2
        if okday[a:b].all():
            HG[k] = np.prod(1 + A[a:b], axis=0) - 1
    D = np.full((NK, 6), np.nan); Tsel = [None] * NK
    for k in range(12, NK):
        if okday[POS[k - 12] + 1: POS[k] + 1].all():
            ex = REL[k] / REL[k - 12] - 1; o = np.argsort(-ex, kind="stable"); T = np.zeros(6); T[o[:2]] = 0.5; D[k] = T - EW; Tsel[k] = o[:2]
    sg = np.full(NK, np.nan)
    for k in range(NK):
        if np.isfinite(D[k]).all() and POS[k] + 1 >= LOOK and okday[POS[k] + 1 - LOOK: POS[k] + 1].all():
            sg[k] = np.std(A[POS[k] + 1 - LOOK: POS[k] + 1, :6] @ D[k], ddof=1) * np.sqrt(252)
    lam = np.ones(NK)
    for k in range(NK):
        h = sg[:k][np.isfinite(sg[:k])]
        if np.isfinite(sg[k]) and len(h) >= HIST:
            lam[k] = min(1.0, np.median(h) / sg[k])
    EVM = (SIG >= START) & np.isfinite(HG[:, 6]) & np.isfinite(D).all(1) & np.isfinite(sg)
    KE = np.flatnonzero(EVM); IDX = SIG[EVM]
    return dict(days=days, SIG=SIG, POS=POS, NK=NK, A=A, nav=nav, HG=HG, D=D, Tsel=Tsel, sg=sg, lam=lam, okday=okday, KE=KE, IDX=IDX)


def analyse(R: pd.DataFrame, name: str) -> tuple[dict, pd.DataFrame]:
    """R: 日收益 (前六列为六风格, 最后一列为基准)。"""
    c = core(R); POS, NK, A, nav, HG, D, sg, lam, KE, IDX = (c[k] for k in ("POS", "NK", "A", "nav", "HG", "D", "sg", "lam", "KE", "IDX"))
    y = pd.Series([float(D[k] @ HG[k, :6]) * 100 for k in KE], index=IDX); v = pd.Series(sg[KE] * 100, index=IDX)
    crash = y <= y.quantile(Q); ng = 5 if len(y) >= 100 else 3
    g = pd.qcut(v.rank(method="first"), ng, labels=False)
    fr = [float(crash[g == i].mean() * 100) for i in range(ng)]; mu = [float(y[g == i].mean()) for i in range(ng)]
    hi, lo = y[g == ng - 1], y[g == 0]; t_hl = float((hi.mean() - lo.mean()) / np.sqrt(hi.var() / len(hi) + lo.var() / len(lo)))
    rho = float(pd.Series(v).rank().corr(y.rank()))
    # 收力度 vs 同平均力度固定 (只计配置换手费)
    D0 = np.nan_to_num(D)

    def run(W):
        Wv = W[KE]; turn = np.r_[0.0, np.abs(np.diff(Wv, axis=0)).sum(1) / 2]
        net = (Wv * HG[KE, :6]).sum(1) - turn * COST
        return pd.Series(np.log1p(net) - np.log1p(HG[KE, 6]), index=IDX)

    xr = run(EW + lam[:, None] * D0); lb = float(lam[KE].mean()); xf = run(EW + lb * D0); x1 = run(EW + D0); xe = run(np.tile(EW, (NK, 1)))
    d = xr - xf

    def rk(x):
        nv = x.cumsum(); n5 = int(np.ceil(0.05 * len(x)))
        return np.array([(nv - nv.cummax()).min(), x.rolling(12).sum().min(), np.sort(x.to_numpy())[:n5].mean()]) * 100

    rr, rf = rk(xr), rk(xf)
    bear = pd.Series([(nav[POS[k], 6] / nav[POS[k - 12], 6] - 1) < 0 for k in KE], index=IDX)
    rb = pd.Series(HG[KE, 6] * 100, index=IDX); m = bear
    if m.sum() >= 12:
        X = np.c_[np.ones(int(m.sum())), (rb[m] * (rb[m] > 0)).to_numpy(), (rb[m] * (rb[m] <= 0)).to_numpy()]
        bb = np.linalg.lstsq(X, y[m].to_numpy(), rcond=None)[0]; e = y[m].to_numpy() - X @ bb
        se = np.sqrt(np.diag(e @ e / (len(e) - 3) * np.linalg.inv(X.T @ X))); up, dn, tup = bb[1], bb[2], bb[1] / se[1]
    else:
        up = dn = tup = np.nan
    row = {"域": name, "起": str(IDX[0].date()), "月数": len(y), "分组数": ng, "崩盘阈值%": float(y.quantile(Q)),
           **{f"崩盘频率 第{i + 1}组%": (fr[i] if i < ng else np.nan) for i in range(5)},
           "崩盘频率 低组%": fr[0], "崩盘频率 高组%": fr[-1], "次月倾斜 低组%": mu[0], "次月倾斜 高组%": mu[-1], "高减低 t": t_hl, "波动与次月倾斜 秩相关": rho,
           "收力度−固定 年化%": float(d.mean() * 1200), "收力度−固定 t": EV.nw_t(d.to_numpy()), "平均λ": lb,
           "规则 最大回撤%": rr[0], "固定 最大回撤%": rf[0], "满仓 最大回撤%": rk(x1)[0], "三项风险都变好": bool((rr > rf).all()),
           "规则 对等权 年化%": float((xr - xe).mean() * 1200), "规则 对等权 t": EV.nw_t((xr - xe).to_numpy()),
           "熊市月数": int(bear.sum()), "熊市 上行斜率": up, "熊市 下行斜率": dn, "熊市 上行 t": tup}
    return row, pd.DataFrame({"倾斜收益%": y, "倾斜波动%": v, "崩盘": crash, "λ": lam[KE], "收力度−固定": d})


OFFENSIVE = (1, 3)  # 六风格列序: 低波红利, 小微, 价值, 成长, 国家, 大市值 —— 进攻风格 = 小微、成长


def panel(R: pd.DataFrame, name: str) -> pd.DataFrame:
    """逐月面板 (第五十七轮): 次月倾斜收益与信号日事前可观测的四个候选维度 (过去 63 个交易日)。"""
    c = core(R); POS, NK, A, HG, D, Tsel, sg, KE, IDX = (c[k] for k in ("POS", "NK", "A", "HG", "D", "Tsel", "sg", "KE", "IDX"))
    rows = []
    for k in KE:
        w = slice(POS[k] + 1 - LOOK, POS[k] + 1); t = A[w, :6] @ D[k]; m = A[w, 6]
        vm = np.var(m, ddof=1); beta = float(np.cov(t, m, ddof=1)[0, 1] / vm) if vm > 0 else np.nan
        vt = np.var(t, ddof=1); mkt_share = float(beta ** 2 * vm / vt) if vt > 0 else np.nan
        dn = float(np.sum(np.minimum(t - t.mean(), 0) ** 2) / np.sum((t - t.mean()) ** 2)) if vt > 0 else np.nan
        h = sg[:k][np.isfinite(sg[:k])]; hv = bool(sg[k] > np.median(h)) if len(h) >= HIST else np.nan
        rows.append({"样本": name, "信号日": c["SIG"][k], "次月倾斜%": float(D[k] @ HG[k, :6]) * 100, "倾斜波动%": sg[k] * 100,
                     "高波动": hv, "市场暴露": beta, "市场部分占比": mkt_share, "进攻风格个数": int(sum(i in OFFENSIVE for i in Tsel[k])),
                     "下行占比": dn, "基准次月%": float(HG[k, 6]) * 100, "基准波动%": float(np.sqrt(vm * 252)) * 100})
    P = pd.DataFrame(rows)
    y = P["次月倾斜%"]; P["大跌"] = y <= y.quantile(Q); P["大涨"] = y >= y.quantile(1 - Q)
    return P
