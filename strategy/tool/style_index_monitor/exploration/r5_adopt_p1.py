"""r5: 采用「候选池 + 按解释力滚动加权」(P1, 36 个月) 后的产物与监控口径 (SPEC.4.13)。
落: 四风格得分、逐月特征权重、风格指数日收益、样本外判据、漂移监控 (低波红利的市场类权重 / 被 Barra 复述比例 / 与现成指数的超额相关)。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r4_barra_check as C  # noqa: E402
import style_lib as L  # noqa: E402

OUT = L.PROJ / "rounds" / "r5" / "results"
OUT.mkdir(parents=True, exist_ok=True)
K0, T, P = C.K0, C.T, C.P
S = C.schemes["P1 按解释力加权"]
S0 = C.schemes["W0 等权(17个描述符)"]
for s in L.STYLES:
    S[s].astype("float32").to_parquet(OUT / f"style_score_{s}.parquet")
W = pd.DataFrame({f"{L.CN[s]}:{L.DESC_CN.get(k, k)}": C.W1[s][:, j] for s in L.STYLES for j, k in enumerate(C.POOL[s])}, index=C.sig).round(4)
W.to_csv(OUT / "feature_weights_monthly.csv", encoding="utf-8")
E = L.Engine(P)
r, r0 = E.evaluate(S, "ind"), E.evaluate(S0, "ind")
r["idx"].assign(bench=E.bench).to_csv(OUT / "style_index_ret_daily.csv", encoding="utf-8")
r0["idx"].assign(bench=E.bench).to_csv(OUT / "style_index_ret_daily_equal17.csv", encoding="utf-8")
# 漂移监控: 逐月
mon = pd.DataFrame(index=C.sig)
mon["低波红利_市场类特征合计权重"] = C.W1["lvd"][:, [k in C.MARKET for k in C.POOL["lvd"]]].sum(1)
for s in L.STYLES:
    v, out = S[s].values, np.full(T, np.nan)
    for t in range(T):
        ok = C.U[t] & ~np.isnan(v[t]) & ~np.isnan(C.XB[t]).any(axis=1)
        X = np.hstack([np.ones((ok.sum(), 1)), C.XB[t][ok]]); y = v[t][ok]
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        out[t] = 1 - ((y - X @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    mon[f"{L.CN[s]}_被Barra复述比例"] = out
    mon[f"{L.CN[s]}_与等权版得分的截面相关"] = [float(pd.Series(S[s].values[t]).corr(pd.Series(S0[s].values[t]))) for t in range(T)]
mon = mon.iloc[K0:].round(3)
mon.to_csv(OUT / "drift_monitor_monthly.csv", encoding="utf-8")
ex_m = r["ex_m"]; ex0 = r0["ex_m"]
summ = {"design": "候选池 42 个特征; 特征方向由经济含义固定; 权重 ∝ 该特征过去 36 个月的截面解释力 (只用已实现收益), 逐月更新; 前 36 个月用池内等权",
        "drift_monitor": {c: {"均值": float(mon[c].mean()), "最低": float(mon[c].min()), "最高": float(mon[c].max()), "最近12月均值": float(mon[c].iloc[-12:].mean())} for c in mon.columns},
        "index_excess_corr_p1_vs_equal17": {L.CN[s]: round(float(ex_m[s].corr(ex0[s])), 2) for s in L.STYLES},
        "full_sample_metrics_p1": {k: v for k, v in r["metrics"].items() if k in ("c1_xs_ratio", "c2_broad_median", "c3_sw_median", "c5_max_pair_corr", "c6_industry_hits", "c7_stage_hit", "c7_stage_total", "pair_corr", "perf", "anchors", "resid_mv_share_mean", "stage_miss")}}
(OUT / "r5_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print(json.dumps(summ["drift_monitor"], ensure_ascii=False, indent=1))
print("风格指数月超额: 新方案 与 等权17描述符版 的相关", summ["index_excess_corr_p1_vs_equal17"])
print("最近一期 (", C.sig[-1].date(), ") 各风格权重最高的三个特征:")
last = W.iloc[-1]
for s in L.STYLES:
    x = last[[c for c in last.index if c.startswith(L.CN[s] + ":")]].sort_values(ascending=False).head(3)
    print("  ", L.CN[s], "→", "、".join(f"{k.split(':')[1]} {v:.0%}" for k, v in x.items()))
