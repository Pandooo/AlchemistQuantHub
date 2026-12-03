"""r6 (SPEC.4.14): 补数据后的 8 个新特征 —— 逐个入池研究 + 入池后的整体样本外评估。"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import pool as PL  # noqa: E402

OUT = L.PROJ / "rounds" / "r6" / "results"
OUT.mkdir(parents=True, exist_ok=True)
K0, WIN = 36, 36
P = L.build_cache()
sig, cols, univ = P["sig"], P["cols"], P["univ"]
T = len(sig)
STY = L.STYLES
zc: dict = {}
L.style_scores(P, {s: [[k] for k in ks] for s, ks in PL.POOL_R6.items()}, zc)
U, R, WT = univ.values, P["ret"].values.astype(float), np.sqrt(P["mv"].values.astype(float))
Z = {k: zc[k].values.astype(float) for ks in PL.POOL_R6.values() for k in ks}


def wcorr(x, y):
    ok = U & ~np.isnan(x) & ~np.isnan(y) & ~np.isnan(WT)
    ww = np.where(ok, WT, 0); sw_ = ww.sum(1)
    xm, ym = np.where(ok, x * ww, 0).sum(1) / sw_, np.where(ok, y * ww, 0).sum(1) / sw_
    xc, yc = np.where(ok, x - xm[:, None], 0), np.where(ok, y - ym[:, None], 0)
    return (xc * yc * ww).sum(1) / np.sqrt((xc ** 2 * ww).sum(1) * (yc ** 2 * ww).sum(1))


R2U = {k: wcorr(Z[k], R) ** 2 for k in Z}


def w_p1(ks):
    M = np.stack([R2U[k] for k in ks], axis=1); W = np.full((T, len(ks)), 1.0 / len(ks))
    for t in range(T):
        idx = np.arange(max(0, t - 1 - WIN), t - 1)
        if len(idx) >= 12:
            m = np.nanmean(M[idx], axis=0)
            if np.isfinite(m).all() and m.sum() > 0:
                W[t] = m / m.sum()
    return W


def pooled(ks, W=None):
    Zs = np.stack([Z[k] for k in ks]); Wt = np.ones((len(ks), T)) if W is None else W.T
    ok = ~np.isnan(Zs)
    num, den = np.where(ok, Zs * Wt[:, :, None], 0).sum(0), np.where(ok, Wt[:, :, None], 0).sum(0)
    raw = np.where((den > 1e-12) & (ok.sum(0) >= math.ceil(len(ks) / 3)), num / np.where(den > 1e-12, den, 1), np.nan)
    return L._standardize(pd.DataFrame(raw, index=sig, columns=cols), univ, P["mv"])


def p1_scheme(pool):
    W = {s: w_p1(pool[s]) for s in STY}
    return {s: pooled(pool[s], W[s]) for s in STY}, W


S_old, W_old = p1_scheme(PL.POOL_R4)
SV = {s: S_old[s].values.astype(float) for s in STY}
XS = np.stack([SV[s] for s in STY], axis=2)

# ════════ 1. 逐个新特征的入池研究 ════════
rows = []
for s in STY:
    for k in PL.GAP[s]:
        z = Z[k]
        cov = {y: float((~np.isnan(P["D"][k].values[sig.get_indexer([pd.Timestamp(d)], method="ffill")[0]]) & U[sig.get_indexer([pd.Timestamp(d)], method="ffill")[0]]).sum()
                        / U[sig.get_indexer([pd.Timestamp(d)], method="ffill")[0]].sum()) for y, d in (("2012", "2012-06-30"), ("2018", "2018-06-30"), ("2025", "2025-06-30"))}
        corr = {ss: float(np.nanmean(wcorr(z, SV[ss])[K0:])) for ss in STY}
        own, other = corr[s], max(v for ss, v in corr.items() if ss != s)
        inc = []
        for t in range(T):
            ok = U[t] & ~np.isnan(R[t]) & ~np.isnan(z[t]) & ~np.isnan(XS[t]).any(axis=1)
            if ok.sum() < 300:
                inc.append(np.nan); continue
            one = np.ones((ok.sum(), 1))
            inc.append(L._wls_r2(R[t][ok], np.hstack([one, XS[t][ok], z[t][ok][:, None]]), WT[t][ok]) - L._wls_r2(R[t][ok], np.hstack([one, XS[t][ok]]), WT[t][ok]))
        inc = pd.Series(inc, index=sig); r2 = pd.Series(R2U[k], index=sig)
        fr = pd.Series(wcorr(z, R), index=sig)
        rows.append({"编号": k, "风格": L.CN[s], "特征": L.DESC_CN[k], "方向": "+" if L.DESC_SIGN[k] > 0 else "−",
                     "覆盖率2012": round(cov["2012"], 2), "覆盖率2018": round(cov["2018"], 2), "覆盖率2025": round(cov["2025"], 2),
                     **{f"与{L.CN[ss]}得分相关": round(v, 2) for ss, v in corr.items()},
                     "归属成立": bool(own > 0 and own > other),
                     "单独解释力%": round(float(r2.mean() * 100), 2), "增量解释力%": round(float(inc.mean() * 100), 2),
                     "解释力2010-14%": round(float(r2.loc[:"2014"].mean() * 100), 2), "解释力2015-19%": round(float(r2.loc["2015":"2019"].mean() * 100), 2),
                     "解释力2020-26%": round(float(r2.loc["2020":].mean() * 100), 2),
                     "与次月收益同向的月份占比": round(float((fr > 0).mean()), 2)})
F = pd.DataFrame(rows)
F.to_csv(OUT / "gap_feature_study.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 280)
print(F.to_string(index=False), flush=True)
admit = {s: [k for k in PL.GAP[s] if bool(F.set_index("编号").at[k, "归属成立"])] for s in STY}
POOL_NEW = {s: PL.POOL_R4[s] + admit[s] for s in STY}
print("\n按入池规则入池:", {L.CN[s]: [L.DESC_CN[k] for k in v] for s, v in admit.items()}, flush=True)
print("未入池 (归属不成立):", {L.CN[s]: [L.DESC_CN[k] for k in PL.GAP[s] if k not in admit[s]] for s in STY}, flush=True)

# ════════ 2. 入池后的整体评估 (样本外) ════════
S_new, W_new = p1_scheme(POOL_NEW)
S_all, W_all = p1_scheme(PL.POOL_R6)
S_w0 = L.style_scores(P, PL.E3, zc)


def slice_panel(k0):
    Q = dict(P)
    for key in ("sig", "entry", "exit"):
        Q[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Q


E = L.Engine(slice_panel(K0))
XB = np.stack([P["B"][k].values for k in L.BARRA], axis=2).astype(float)


def span(S, s):
    v, r2 = S[s].values, []
    for t in range(K0, T, 3):
        ok = U[t] & ~np.isnan(v[t]) & ~np.isnan(XB[t]).any(axis=1)
        X = np.hstack([np.ones((ok.sum(), 1)), XB[t][ok]]); y = v[t][ok]
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        r2.append(1 - ((y - X @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum())
    return round(float(np.mean(r2)), 2)


res, full = [], {}
for nm, S, W, pool in (("等权 17 个描述符", S_w0, None, None), ("第四轮的池 42 个 (按解释力加权)", S_old, W_old, PL.POOL_R4),
                       (f"新池 {sum(len(v) for v in POOL_NEW.values())} 个 (按规则入池)", S_new, W_new, POOL_NEW), ("全部 50 个 (不筛, 对照)", S_all, W_all, PL.POOL_R6)):
    m = E.evaluate({s: S[s].iloc[K0:] for s in STY}, "ind")["metrics"]; full[nm] = m
    mk = None if W is None else round(float(W["lvd"][K0:, [k in PL.MARKET for k in pool["lvd"]]].sum(1).mean()), 2)
    res.append({"方案": nm, "硬判据通过(7项)": int(sum(v for k, v in m["pass"].items() if k not in ("c8", "c9"))), "1截面解释力比": round(m["c1_xs_ratio"], 3),
                "2宽基": round(m["c2_broad_median"], 3), "3行业": round(m["c3_sw_median"], 3), "低波红利×成长": m["pair_corr"]["低波红利×成长"],
                "6行业归属": m["c6_industry_hits"], "7阶段命中": f"{m['c7_stage_hit']}/{m['c7_stage_total']}", "残差市值占比": round(m["resid_mv_share_mean"], 2),
                "红利低波锚": m["anchors"]["低波红利"].get("中证红利低波"), "中证银行锚": m["anchors"]["低波红利"].get("中证银行"), "中证2000锚": m["anchors"][L.CN["micro"]].get("中证2000"),
                "中证消费锚": m["anchors"]["价值"].get("中证消费"), "创业板锚": m["anchors"]["成长"].get("创业板指"),
                "低波红利市场类权重": mk, "低波红利被Barra复述": span(S, "lvd"), "价值被Barra复述": span(S, "valq"), "成长被Barra复述": span(S, "growth"),
                **{f"{L.CN[s]}超额": m["perf"][L.CN[s]]["年化超额"] for s in STY}, "未命中": "；".join(m["stage_miss"])})
TB = pd.DataFrame(res)
TB.to_csv(OUT / "pool_oos.csv", index=False, encoding="utf-8")
print("\n" + TB.drop(columns=["未命中"]).to_string(index=False))
for _, r in TB.iterrows():
    print("  未命中 |", r["方案"], "→", r["未命中"])
# 新特征拿到的权重
wr = []
for s in STY:
    for k in admit[s]:
        j = POOL_NEW[s].index(k)
        wr.append({"风格": L.CN[s], "特征": L.DESC_CN[k], "池内等权时": round(1 / len(POOL_NEW[s]), 3), "样本外平均权重": round(float(W_new[s][K0:, j].mean()), 3),
                   "最低": round(float(W_new[s][K0:, j].min()), 3), "最高": round(float(W_new[s][K0:, j].max()), 3), "最近12月": round(float(W_new[s][-12:, j].mean()), 3)})
WR = pd.DataFrame(wr)
WR.to_csv(OUT / "gap_feature_weights.csv", index=False, encoding="utf-8")
print("\n新特征拿到的权重:\n" + WR.to_string(index=False))
(OUT / "r6_summary.json").write_text(json.dumps({"admit": {L.CN[s]: [L.DESC_CN[k] for k in v] for s, v in admit.items()}, "oos": res, "metrics": full}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
for s in STY:
    S_new[s].astype("float32").to_parquet(OUT / f"style_score_{s}.parquet")
pd.DataFrame({f"{L.CN[s]}:{L.DESC_CN.get(k, k)}": W_new[s][:, j] for s in STY for j, k in enumerate(POOL_NEW[s])}, index=sig).round(4).to_csv(OUT / "feature_weights_monthly.csv", encoding="utf-8")
