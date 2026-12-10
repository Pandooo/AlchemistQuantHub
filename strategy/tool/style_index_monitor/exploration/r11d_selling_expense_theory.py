"""r11 之四 (描述性, 回答用户 2026-11-23 的追问「销售费用率加入价值的理论基础是什么」):
销售费用率的截面差异有多少是行业差异; 同行业内它与盈利能力、定价权指标是什么关系; 它的增量解释力来自行业之间还是行业之内。"""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import pool as PL  # noqa: E402,F401

OUT, SRC, K0 = L.PROJ / "rounds" / "r11" / "results", L.PROJ / "rounds" / "r7" / "results", 36
CONSUMER = [801120, 801110, 801150, 801980, 801210, 801200, 801130, 801140, 801880, 801010]
P = L.build_cache()
sig, cols, univ, T = P["sig"], P["cols"], P["univ"], len(P["sig"])
U, RET, WT, ind = univ.values, P["ret"].values.astype(float), np.sqrt(P["mv"].values.astype(float)), P["ind"].values
DN = pickle.loads((OUT / "new_descriptors.pkl").read_bytes())
se_raw = DN["V19"].values.astype(float)
z = {"销售费用率": L.winsor_z(DN["V19"], univ).values.astype(float), "ROE": L.winsor_z(P["D"]["V1"], univ).values.astype(float),
     "毛利率": L.winsor_z(P["D"]["V2"], univ).values.astype(float), "投入资本回报率": L.winsor_z(P["D"]["V4"], univ).values.astype(float),
     "ROE稳定性": L.winsor_z(P["D"]["V3"], univ).values.astype(float), "毛利率波动(低)": -L.winsor_z(P["D"]["V15"], univ).values.astype(float)}
S = {s: pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=sig, columns=cols).values.astype(float) for s in L.STYLES}
S["valq"] = pd.read_parquet(OUT / "style_score_valq__纠错+归属复核.parquet").reindex(index=sig, columns=cols).values.astype(float)
# 净利率 = ROE 之外更直接的「销售费用吃掉多少利润」: 用 毛利率 − 销售费用率 的差 (原始值) 做同业对照
gpm_raw = P["D"]["V2"].values.astype(float)


def wls_r2(y, X, w):
    sw_ = np.sqrt(w)
    b, *_ = np.linalg.lstsq(X * sw_[:, None], y * sw_, rcond=None)
    res = y - X @ b
    return 1 - np.sum(w * res ** 2) / np.sum(w * (y - np.average(y, weights=w)) ** 2)


def demean_by(v, g):
    s = pd.Series(v); return (s - s.groupby(g).transform("mean")).values, s.groupby(g).transform("mean").values


rows = []
for t in range(K0, T):
    x = z["销售费用率"][t]
    ok = U[t] & ~np.isnan(x) & ~np.isnan(ind[t])
    g = ind[t][ok]
    within, between = demean_by(x[ok], g)
    r = {"行业解释的方差占比": 1 - within.var() / x[ok].var()}
    for nm in ("ROE", "毛利率", "投入资本回报率", "ROE稳定性", "毛利率波动(低)"):
        y = z[nm][t][ok]; m = ~np.isnan(y)
        r[f"全市场相关|{nm}"] = np.corrcoef(x[ok][m], y[m])[0, 1]
        yw, _ = demean_by(pd.Series(y[m]).values, g[m]); xw, _ = demean_by(x[ok][m], g[m])
        r[f"同行业内相关|{nm}"] = np.corrcoef(xw, yw)[0, 1]
        cm = m & np.isin(g, CONSUMER)
        yc, _ = demean_by(y[cm], g[cm]); xc, _ = demean_by(x[ok][cm], g[cm])
        r[f"消费类同行业内相关|{nm}"] = np.corrcoef(xc, yc)[0, 1]
    # 增量解释力: 行业之间的部分 vs 行业之内的部分
    ok2 = ok & ~np.isnan(RET[t]) & np.all([~np.isnan(S[s][t]) for s in L.STYLES], axis=0)
    g2 = ind[t][ok2]; w2, b2 = demean_by(x[ok2], g2)
    y, w, one = RET[t][ok2], WT[t][ok2], np.ones((int(ok2.sum()), 1))
    X4 = np.column_stack([S[s][t][ok2] for s in L.STYLES])
    base = wls_r2(y, np.hstack([one, X4]), w)
    r["增量|整体"] = wls_r2(y, np.hstack([one, X4, x[ok2][:, None]]), w) - base
    r["增量|只用行业均值部分"] = wls_r2(y, np.hstack([one, X4, b2[:, None]]), w) - base
    r["增量|只用同行业内部分"] = wls_r2(y, np.hstack([one, X4, w2[:, None]]), w) - base
    rows.append(r)
R = pd.DataFrame(rows, index=sig[K0:]).mean()
pd.set_option("display.width", 200)
print("[销售费用率: 样本外月均]\n", R.round(3).to_string())
# 食品饮料内: 最新一期销售费用率与毛利率、ROE (原始值) 的对照
t = T - 1
fb = U[t] & (ind[t] == 801120) & ~np.isnan(se_raw[t])
d = pd.DataFrame({"销售费用率": se_raw[t][fb], "毛利率": gpm_raw[t][fb], "ROE": P["D"]["V1"].values[t][fb], "流通市值(亿)": P["mv"].values[t][fb] / 1e8}, index=cols[fb])
d = d.sort_values("流通市值(亿)", ascending=False)
print("\n[食品饮料, 最新一期, 流通市值前 12]\n", d.head(12).round(3).to_string())
print("\n食品饮料内 销售费用率 与 ROE 的秩相关:", round(float(d["销售费用率"].corr(d["ROE"], method="spearman")), 2), "| 与流通市值:", round(float(d["销售费用率"].corr(d["流通市值(亿)"], method="spearman")), 2), "| 只数", len(d))
R.round(4).to_csv(OUT / "selling_expense_theory_check.csv", encoding="utf-8")
