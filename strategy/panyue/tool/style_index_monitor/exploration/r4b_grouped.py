"""r4b (SPEC.4.12): 大类等权、类内按解释力加权 (G1) 及其不看数据的对照 (G0), 与 W0 / P0 / P1 同窗口比较。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r4_barra_check as C  # noqa: E402  (加载面板、候选池、各特征的逐月解释力、P1 权重)
import style_lib as L  # noqa: E402

OUT, K0, WIN, T = C.OUT, C.K0, C.WIN, C.T
GROUPS = {
    "lvd": [["L1", "L7", "L6", "L10"], ["L4", "L5"], ["L2", "L3", "L13"], ["L8"]],
    "micro": [["M1"], ["M2", "M6"], ["M3"], ["M4", "M8"]],
    "valq": [["V1", "V4", "V8"], ["V2", "V15", "V11", "V12"], ["V3", "V6"], ["V5", "V13"], ["V7", "V9", "V10"]],
    "growth": [["G3", "G5", "G6", "G10", "G13"], ["G4", "G9", "G12", "G15", "G1"], ["G7", "G8"]],
}
for s, gs in GROUPS.items():
    assert sorted(k for g in gs for k in g) == sorted(C.POOL[s]), s


def w_grouped(s: str, data: bool) -> np.ndarray:
    ks, gs = C.POOL[s], GROUPS[s]
    W = np.zeros((T, len(ks)))
    for g in gs:
        cols_ = [ks.index(k) for k in g]
        M = np.stack([C.R2U[k] for k in g], axis=1)
        for t in range(T):
            w = np.full(len(g), 1.0 / len(g))
            idx = np.arange(max(0, t - 1 - WIN), t - 1)
            if data and len(idx) >= 12:
                m = np.nanmean(M[idx], axis=0)
                if np.isfinite(m).all() and m.sum() > 0:
                    w = m / m.sum()
            W[t, cols_] = w / len(gs)
    return W


WG0 = {s: w_grouped(s, False) for s in L.STYLES}
WG1 = {s: w_grouped(s, True) for s in L.STYLES}
schemes = dict(C.schemes)
schemes["G0 大类等权、类内等权"] = {s: C.pooled(s, WG0[s]) for s in L.STYLES}
schemes["G1 大类等权、类内按解释力加权"] = {s: C.pooled(s, WG1[s]) for s in L.STYLES}


def slice_panel(k0):
    Q = dict(C.P)
    for key in ("sig", "entry", "exit"):
        Q[key] = C.P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = C.P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in C.P["B"].items()}
    return Q


E = L.Engine(slice_panel(K0))
rows = []
for nm, S in schemes.items():
    m = E.evaluate({s: S[s].iloc[K0:] for s in L.STYLES}, "ind")["metrics"]
    span = {}
    for s in L.STYLES:
        v, r2 = S[s].values, []
        for t in range(K0, T, 3):
            ok = C.U[t] & ~np.isnan(v[t]) & ~np.isnan(C.XB[t]).any(axis=1)
            X = np.hstack([np.ones((ok.sum(), 1)), C.XB[t][ok]]); y = v[t][ok]
            b, *_ = np.linalg.lstsq(X, y, rcond=None)
            r2.append(1 - ((y - X @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum())
        span[s] = float(np.mean(r2))
    rows.append({"方案": nm, "硬判据通过(7项)": int(sum(v for k, v in m["pass"].items() if k not in ("c8", "c9"))), "1截面解释力比": round(m["c1_xs_ratio"], 3),
                 "2宽基": round(m["c2_broad_median"], 3), "3行业": round(m["c3_sw_median"], 3), "低波红利×成长": m["pair_corr"]["低波红利×成长"], "5最大相关": round(m["c5_max_pair_corr"], 2),
                 "6行业归属": m["c6_industry_hits"], "7阶段命中": f"{m['c7_stage_hit']}/{m['c7_stage_total']}", "残差市值占比": round(m["resid_mv_share_mean"], 2),
                 "红利低波锚": m["anchors"]["低波红利"].get("中证红利低波"), "中证2000锚": m["anchors"]["高波低流"].get("中证2000"), "中证消费锚": m["anchors"]["价值"].get("中证消费"),
                 "创业板锚": m["anchors"]["成长"].get("创业板指"), "低波红利被Barra复述": round(span["lvd"], 2), "成长被Barra复述": round(span["growth"], 2),
                 "价值被Barra复述": round(span["valq"], 2), "低波红利超额": m["perf"]["低波红利"]["年化超额"], "成长超额": m["perf"]["成长"]["年化超额"],
                 "价值超额": m["perf"]["价值"]["年化超额"], "高波低流超额": m["perf"]["高波低流"]["年化超额"], "未命中": "；".join(m["stage_miss"])})
    print({k: v for k, v in rows[-1].items() if k != "未命中"}, flush=True)
TB = pd.DataFrame(rows)
TB.to_csv(OUT / "G_grouped_oos.csv", index=False, encoding="utf-8")
mk = lambda W, s: float(W[s][K0:, [k in C.MARKET for k in C.POOL[s]]].sum(1).mean())  # noqa: E731
print("\n低波红利的市场类特征合计权重: G0", round(mk(WG0, "lvd"), 2), "| G1 均值", round(mk(WG1, "lvd"), 2), "| P1 均值", round(mk(C.W1, "lvd"), 2))
pd.set_option("display.width", 280)
print("\n" + TB.drop(columns=["未命中"]).to_string(index=False))
print("\n未命中的先验断言:")
for _, r in TB.iterrows():
    print(" ", r["方案"], "→", r["未命中"])
pd.DataFrame({f"{L.CN[s]}:{L.DESC_CN.get(k, k)}": WG1[s][:, j] for s in L.STYLES for j, k in enumerate(C.POOL[s])}, index=C.sig).round(4).to_csv(OUT / "g1_weights_monthly.csv", encoding="utf-8")
for s in L.STYLES:
    schemes["G1 大类等权、类内按解释力加权"][s].astype("float32").to_parquet(OUT / f"g1_score_{s}.parquet")
