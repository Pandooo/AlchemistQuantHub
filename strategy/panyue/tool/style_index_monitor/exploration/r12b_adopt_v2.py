"""r12 之二 (SPEC.4.30): 落新版四风格产物 —— 价值换成 r12a 的定版得分, 其余三个风格沿用第七轮采用版。
产物落 rounds/r12/results/, 不覆盖 rounds/r7/results/。"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

OLD, OUT, K0 = L.PROJ / "rounds" / "r7" / "results", L.PROJ / "rounds" / "r12" / "results", 36
STY, CN = L.STYLES, L.CN
P = L.build_cache()
sig, cols, T = P["sig"], P["cols"], len(P["sig"])
for s in ("lvd", "micro", "growth"):
    shutil.copyfile(OLD / f"style_score_{s}.parquet", OUT / f"style_score_{s}.parquet")
shutil.copyfile(OLD / "style_index_ret_daily_equal17.csv", OUT / "style_index_ret_daily_equal17.csv")
S = {s: pd.read_parquet(OUT / f"style_score_{s}.parquet").reindex(index=sig, columns=cols) for s in STY}
S_old = {s: pd.read_parquet(OLD / f"style_score_{s}.parquet").reindex(index=sig, columns=cols) for s in STY}
wm = pd.read_csv(OLD / "feature_weights_monthly.csv", index_col=0, parse_dates=True)
wv = pd.read_csv(OUT / "valq_feature_weights_monthly.csv", index_col=0, parse_dates=True)
wm = pd.concat([wm[[c for c in wm.columns if not c.startswith("价值:")]], wv.add_prefix("价值:")], axis=1)
wm.to_csv(OUT / "feature_weights_monthly.csv", encoding="utf-8")
Ef = L.Engine(P)
rf = Ef.evaluate(S, "ind")
rf["idx"].assign(bench=Ef.bench).to_csv(OUT / "style_index_ret_daily.csv", encoding="utf-8")


def slice_panel(k0):
    Q = dict(P)
    for key in ("sig", "entry", "exit"):
        Q[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Q


E = L.Engine(slice_panel(K0))


def line(nm, m):
    return {"方案": nm, "硬判据通过(7项)": int(sum(v for k, v in m["pass"].items() if k not in ("c8", "c9"))), "截面解释力比": round(m["c1_xs_ratio"], 3), "宽基": round(m["c2_broad_median"], 3),
            "行业": round(m["c3_sw_median"], 3), "残差稳定(变异系数)": round(m["c4_resid_cv"], 3), "最大两两相关": round(m["c5_max_pair_corr"], 2), "行业归属": m["c6_industry_hits"],
            "阶段命中": f"{m['c7_stage_hit']}/{m['c7_stage_total']}", "残差市值占比": round(m["resid_mv_share_mean"], 2), **{k: v for k, v in m["pair_corr"].items()},
            "中证消费锚": m["anchors"]["价值"].get("中证消费"), **{f"{CN[s]}超额": m["perf"][CN[s]]["年化超额"] for s in STY}, **{f"{CN[s]}超额回撤": m["perf"][CN[s]]["超额最大回撤"] for s in STY}}


m_new = E.evaluate({s: S[s].iloc[K0:] for s in STY}, "ind")["metrics"]
m_old = E.evaluate({s: S_old[s].iloc[K0:] for s in STY}, "ind")["metrics"]
TB = pd.DataFrame([line("第七轮采用版 (价值 14 个特征)", m_old), line("新版 (价值 11 个特征, 剔除金融业)", m_new)])
TB.to_csv(OUT / "adopted_oos.csv", index=False, encoding="utf-8")
XB = np.stack([P["B"][k].values for k in L.BARRA], axis=2).astype(float)
U = P["univ"].values
rep = {}
for nm, SS in (("旧", S_old), ("新", S)):
    v, out = SS["valq"].values.astype(float), []
    for t in range(K0, T):
        ok = U[t] & ~np.isnan(v[t]) & ~np.isnan(XB[t]).any(axis=1)
        X = np.hstack([np.ones((ok.sum(), 1)), XB[t][ok]]); y = v[t][ok]
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        out.append(1 - ((y - X @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum())
    rep[nm] = float(np.mean(out))
summ = {"design": "低波红利 11、高波低流 6、成长 12 个特征沿用第七轮采用版; 价值 11 个特征 (ROE、毛利率、ROE稳定性、投入资本回报率、带息负债占比(低)、资产毛利率、重资产占比(低)、预收款占比、类现金资产占比(更正)、毛利率波动(低)、自由现金流占总资产), 金融业不参与价值打分; 权重按过去 36 个月截面解释力滚动",
        "oos": TB.to_dict("records"), "stage_miss_new": m_new["stage_miss"], "stage_miss_old": m_old["stage_miss"], "broad_new": m_new["broad"], "broad_old": m_old["broad"],
        "value_replicated_by_barra": rep, "industry": m_new["industry"]}
(OUT / "r12_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
print(TB.T.to_string()); print("未命中(新):", m_new["stage_miss"]); print("宽基(新):", m_new["broad"], "\n宽基(旧):", m_old["broad"]); print("价值被 Barra 十风格复述比例:", rep); print("DONE")
