"""r7 (SPEC.4.16): 现行采用版 —— 43 个特征 (第四轮的 42 个 + 低波红利加入「第一大股东国有」), 按过去 36 个月截面解释力滚动加权。
落: 四风格得分、逐月特征权重、风格指数日收益 (含等权 17 描述符对照)、样本外判据、常设漂移监控。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r6_gap_features as R  # noqa: E402
import style_lib as L  # noqa: E402
import pool as PL  # noqa: E402

OUT = L.PROJ / "rounds" / "r7" / "results"
OUT.mkdir(parents=True, exist_ok=True)
K0, T, STY = R.K0, R.T, L.STYLES
POOL = PL.POOL_ADOPTED
S, W = R.p1_scheme(POOL)
S0 = R.S_w0
for s in STY:
    S[s].astype("float32").to_parquet(OUT / f"style_score_{s}.parquet")
WM = pd.DataFrame({f"{L.CN[s]}:{L.DESC_CN.get(k, k)}": W[s][:, j] for s in STY for j, k in enumerate(POOL[s])}, index=R.sig).round(4)
WM.to_csv(OUT / "feature_weights_monthly.csv", encoding="utf-8")
m_oos = R.E.evaluate({s: S[s].iloc[K0:] for s in STY}, "ind")["metrics"]
m_old = R.full["第四轮的池 42 个 (按解释力加权)"]
m_w0 = R.full["等权 17 个描述符"]
Ef = L.Engine(R.P)
rf, r0 = Ef.evaluate(S, "ind"), Ef.evaluate(S0, "ind")
rf["idx"].assign(bench=Ef.bench).to_csv(OUT / "style_index_ret_daily.csv", encoding="utf-8")
r0["idx"].assign(bench=Ef.bench).to_csv(OUT / "style_index_ret_daily_equal17.csv", encoding="utf-8")
mon = pd.DataFrame(index=R.sig)
mon["低波红利_市场类特征合计权重"] = W["lvd"][:, [k in PL.MARKET for k in POOL["lvd"]]].sum(1)
for s in STY:
    v, out = S[s].values, np.full(T, np.nan)
    for t in range(T):
        ok = R.U[t] & ~np.isnan(v[t]) & ~np.isnan(R.XB[t]).any(axis=1)
        X = np.hstack([np.ones((ok.sum(), 1)), R.XB[t][ok]]); y = v[t][ok]
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        out[t] = 1 - ((y - X @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    mon[f"{L.CN[s]}_被Barra复述比例"] = out
    mon[f"{L.CN[s]}_与等权版得分的截面相关"] = [float(pd.Series(v[t]).corr(pd.Series(S0[s].values[t]))) for t in range(T)]
mon = mon.iloc[K0:].round(3)
mon.to_csv(OUT / "drift_monitor_monthly.csv", encoding="utf-8")


def line(nm, m, mk):
    return {"方案": nm, "硬判据通过(7项)": int(sum(v for k, v in m["pass"].items() if k not in ("c8", "c9"))), "截面解释力比": round(m["c1_xs_ratio"], 3),
            "宽基": round(m["c2_broad_median"], 3), "行业": round(m["c3_sw_median"], 3), "低波红利×成长": m["pair_corr"]["低波红利×成长"], "行业归属": m["c6_industry_hits"],
            "阶段命中": f"{m['c7_stage_hit']}/{m['c7_stage_total']}", "残差市值占比": round(m["resid_mv_share_mean"], 2), "红利低波锚": m["anchors"]["低波红利"].get("中证红利低波"),
            "中证银行锚": m["anchors"]["低波红利"].get("中证银行"), "中证2000锚": m["anchors"][L.CN["micro"]].get("中证2000"), "中证消费锚": m["anchors"]["价值"].get("中证消费"),
            "创业板锚": m["anchors"]["成长"].get("创业板指"), "低波红利市场类权重": mk, **{f"{L.CN[s]}超额": m["perf"][L.CN[s]]["年化超额"] for s in STY},
            **{f"{L.CN[s]}超额回撤": m["perf"][L.CN[s]]["超额最大回撤"] for s in STY}}


mk_old = round(float(R.W_old["lvd"][K0:, [k in PL.MARKET for k in PL.POOL_R4["lvd"]]].sum(1).mean()), 2)
TB = pd.DataFrame([line("等权 17 个描述符 (常设对照)", m_w0, None), line("第四轮的池 42 个", m_old, mk_old),
                   line("采用版 43 个 (加入第一大股东国有)", m_oos, round(float(mon["低波红利_市场类特征合计权重"].mean()), 2))])
TB.to_csv(OUT / "adopted_oos.csv", index=False, encoding="utf-8")
j9 = POOL["lvd"].index("L9")
summ = {"design": "43 个特征; 方向由经济含义固定; 权重 ∝ 过去 36 个月的截面解释力 (只用已实现收益), 逐月更新; 前 36 个月池内等权; 各取得分最高 10%, 流通市值平方根加权; 基准中证全指全收益",
        "pool": {L.CN[s]: [L.DESC_CN[k] for k in POOL[s]] for s in STY},
        "oos": TB.to_dict("records"), "stage_miss": m_oos["stage_miss"], "pair_corr": m_oos["pair_corr"], "broad": m_oos["broad"],
        "soe_weight": {"样本外均值": float(W["lvd"][K0:, j9].mean()), "最近12月": float(W["lvd"][-12:, j9].mean())},
        "drift_monitor": {c: {"均值": float(mon[c].mean()), "最低": float(mon[c].min()), "最高": float(mon[c].max()), "最近12月均值": float(mon[c].iloc[-12:].mean())} for c in mon.columns},
        "latest_top_features": {L.CN[s]: {k.split(":")[1]: float(v) for k, v in WM.iloc[-1][[c for c in WM.columns if c.startswith(L.CN[s] + ":")]].sort_values(ascending=False).head(4).items()} for s in STY}}
(OUT / "r7_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 270)
print("\n" + TB.to_string(index=False))
print("\n未命中的先验断言:", m_oos["stage_miss"])
print("第一大股东国有的权重:", {k: round(v, 3) for k, v in summ["soe_weight"].items()})
print("漂移监控:", json.dumps({k: {a: round(b, 3) for a, b in v.items()} for k, v in summ["drift_monitor"].items() if "低波红利" in k}, ensure_ascii=False))
print("最近一期权重最高的特征:", json.dumps({s: {k: round(v, 2) for k, v in d.items()} for s, d in summ["latest_top_features"].items()}, ensure_ascii=False))
