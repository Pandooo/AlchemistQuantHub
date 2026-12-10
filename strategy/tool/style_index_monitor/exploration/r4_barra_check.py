"""r4 补充核查: 滚动定权重是否把风格推成「换了名字的 Barra」。
① 各方案里市场类特征 (市值、Beta、残差波动、成交额、换手、非流动性、散户交易占比) 的合计权重;
② 风格得分被 Barra 十风格暴露线性复述的比例 (逐月截面回归的 R²)。"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

OUT = L.PROJ / "rounds" / "r4" / "results"
K0, WIN = 36, 36
P = L.build_cache()
sig, cols, univ = P["sig"], P["cols"], P["univ"]
T = len(sig)
L.DESC_SIGN.update({"L8": 1, "L10": 1, "L13": -1, "M6": 1, "M8": 1, "V11": 1, "V12": 1, "V13": 1, "V15": -1, "G12": 1, "G13": 1, "G15": 1})
L.DESC_CN.update({"L8": "大市值", "L10": "分红持续性", "L13": "低换手", "M6": "非流动性", "M8": "散户交易占比", "V11": "占用上下游资金", "V12": "预收款占比",
                  "V13": "类现金资产占比", "V15": "毛利率波动", "G12": "预期净利三个月变化", "G13": "盈利加速", "G15": "下一年度预期净利增速"})
POOL = {"lvd": ["L1", "L7", "L2", "L3", "L4", "L5", "L6", "L8", "L10", "L13"], "micro": ["M1", "M2", "M3", "M4", "M6", "M8"],
        "valq": ["V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9", "V10", "V11", "V12", "V13", "V15"],
        "growth": ["G1", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G12", "G13", "G15"]}
MARKET = {"L2", "L3", "L8", "L13", "M1", "M2", "M3", "M6", "M8"}      # 由价格、成交、市值直接算出的特征
E3 = {"lvd": L._one("L1", "L7", "L2", "L3"), "micro": L._one("M1", "M2", "M3"), "valq": L._one("V1", "V2", "V3", "V7", "V8"), "growth": L._one("G3", "G4", "G5", "G7", "G9")}
zc: dict = {}
L.style_scores(P, {s: [[k] for k in ks] for s, ks in POOL.items()}, zc)
Z = {k: zc[k].values.astype(float) for ks in POOL.values() for k in ks}
U, R, WT = univ.values, P["ret"].values.astype(float), np.sqrt(P["mv"].values.astype(float))


def wcorr2(x):
    ok = U & ~np.isnan(x) & ~np.isnan(R) & ~np.isnan(WT)
    ww = np.where(ok, WT, 0); sw_ = ww.sum(1)
    xm, ym = np.where(ok, x * ww, 0).sum(1) / sw_, np.where(ok, R * ww, 0).sum(1) / sw_
    xc, yc = np.where(ok, x - xm[:, None], 0), np.where(ok, R - ym[:, None], 0)
    return ((xc * yc * ww).sum(1) / np.sqrt((xc ** 2 * ww).sum(1) * (yc ** 2 * ww).sum(1))) ** 2


R2U = {k: wcorr2(Z[k]) for k in Z}


def w_p1(s):
    ks = POOL[s]; M = np.stack([R2U[k] for k in ks], axis=1); W = np.full((T, len(ks)), 1.0 / len(ks))
    for t in range(T):
        idx = np.arange(max(0, t - 1 - WIN), t - 1)
        if len(idx) >= 12:
            m = np.nanmean(M[idx], axis=0)
            if np.isfinite(m).all() and m.sum() > 0:
                W[t] = m / m.sum()
    return W


def pooled(s, W=None):
    ks = POOL[s]; Zs = np.stack([Z[k] for k in ks]); Wt = np.ones((len(ks), T)) if W is None else W.T
    ok = ~np.isnan(Zs)
    num, den = np.where(ok, Zs * Wt[:, :, None], 0).sum(0), np.where(ok, Wt[:, :, None], 0).sum(0)
    raw = np.where((den > 1e-12) & (ok.sum(0) >= math.ceil(len(ks) / 3)), num / np.where(den > 1e-12, den, 1), np.nan)
    return L._standardize(pd.DataFrame(raw, index=sig, columns=cols), univ, P["mv"])


W1 = {s: w_p1(s) for s in L.STYLES}
schemes = {"W0 等权(17个描述符)": L.style_scores(P, E3, zc), "P0 全池等权": {s: pooled(s) for s in L.STYLES}, "P1 按解释力加权": {s: pooled(s, W1[s]) for s in L.STYLES}}
XB = np.stack([P["B"][k].values for k in L.BARRA], axis=2).astype(float)
rows = []
for nm, S in schemes.items():
    r = {"方案": nm}
    for s in L.STYLES:
        v, r2 = S[s].values, []
        for t in range(K0, T, 3):
            ok = U[t] & ~np.isnan(v[t]) & ~np.isnan(XB[t]).any(axis=1)
            X = np.hstack([np.ones((ok.sum(), 1)), XB[t][ok]]); y = v[t][ok]
            b, *_ = np.linalg.lstsq(X, y, rcond=None)
            r2.append(1 - ((y - X @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum())
        r[L.CN[s]] = round(float(np.mean(r2)), 2)
    rows.append(r)
SPAN = pd.DataFrame(rows)
mk = []
for s in L.STYLES:
    ks = POOL[s]; m = np.array([k in MARKET for k in ks])
    e3 = [k for g in E3[s] for k in g]
    mk.append({"风格": L.CN[s], "市场类特征数/池内总数": f"{int(m.sum())}/{len(ks)}", "W0 等权": round(float(np.mean([k in MARKET for k in e3])), 2), "P0 全池等权": round(float(m.mean()), 2),
               "P1 均值": round(float(W1[s][K0:, m].sum(1).mean()), 2), "P1 最低": round(float(W1[s][K0:, m].sum(1).min()), 2), "P1 最高": round(float(W1[s][K0:, m].sum(1).max()), 2)})
MK = pd.DataFrame(mk)
SPAN.to_csv(OUT / "barra_span.csv", index=False, encoding="utf-8"); MK.to_csv(OUT / "market_feature_weight_share.csv", index=False, encoding="utf-8")
print("风格得分被 Barra 十风格线性复述的比例 (样本外逐月截面 R² 的均值):\n" + SPAN.to_string(index=False))
print("\n市场类特征的合计权重:\n" + MK.to_string(index=False))
pd.DataFrame({f"{L.CN[s]}:{L.DESC_CN.get(k, k)}": W1[s][:, j] for s in L.STYLES for j, k in enumerate(POOL[s])}, index=sig).round(4).to_csv(OUT / "p1_weights_monthly.csv", encoding="utf-8")
