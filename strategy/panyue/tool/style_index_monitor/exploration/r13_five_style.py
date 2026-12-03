"""r13 (SPEC.4.33): 五风格 (四风格第三版 + 国家风格) 的产物与七项判据。四风格的产物 rounds/r12/results 不动; 本轮落 rounds/r13/results。"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402

OUT, K0 = N.R13, 36
OUT.mkdir(parents=True, exist_ok=True)
P = L.build_cache()
sig, cols = P["sig"], P["cols"]
FOUR = list(L.STYLES)


def slice_panel(k0):
    Q = dict(P)
    for key in ("sig", "entry", "exit"):
        Q[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Q


# 四风格 (切换前先评估, 作对照)
S4 = {s: pd.read_parquet(N.R12 / f"style_score_{s}.parquet").reindex(index=sig, columns=cols) for s in FOUR}
E4 = L.Engine(slice_panel(K0))
m4 = E4.evaluate({s: S4[s].iloc[K0:] for s in FOUR}, "ind")["metrics"]
S5, raw = N.five_style(P)                                      # 此后 L.STYLES 为五个
FIVE = list(L.STYLES)
for s in FOUR:
    shutil.copyfile(N.R12 / f"style_score_{s}.parquet", OUT / f"style_score_{s}.parquet")
S5["nation"].astype("float32").to_parquet(OUT / "style_score_nation.parquet")
E5 = L.Engine(slice_panel(K0))
r5 = E5.evaluate({s: S5[s].iloc[K0:] for s in FIVE}, "ind"); m5 = r5["metrics"]
Ef = L.Engine(P)
rf = Ef.evaluate(S5, "ind")
rf["idx"].assign(bench=Ef.bench).to_csv(OUT / "style_index_ret_daily.csv", encoding="utf-8")
wm = pd.read_csv(N.R12 / "feature_weights_monthly.csv", index_col=0)
for k, nm in N.FEATURES.items():
    wm[f"国家:{nm}"] = round(1 / 3, 4)
wm.to_csv(OUT / "feature_weights_monthly.csv", encoding="utf-8")
# 成分构成
ind, MV = P["ind"].values, E5.mv
SW = {801080: "电子", 801730: "电力设备", 801890: "机械设备", 801880: "汽车", 801110: "家用电器", 801030: "基础化工", 801140: "轻工制造", 801130: "纺织服饰", 801740: "国防军工",
      801770: "通信", 801150: "医药生物", 801050: "有色金属", 801040: "钢铁", 801710: "建筑材料"}
cp, pct = [], []
for j, p in enumerate(r5["picks"]["nation"]):
    t = K0 + j; w = np.sqrt(MV[j, p]); w = w / w.sum()
    cp.append(pd.Series(w).groupby(ind[t, p]).sum()); pct.append(float((pd.Series(P["mv"].values[t]).where(P["univ"].values[t]).rank(pct=True).values[p] * w).sum()))
cp = pd.DataFrame(cp).fillna(0).mean().sort_values(ascending=False)


def line(nm, m, n_ind):
    return {"体系": nm, "硬判据通过(7项)": int(sum(v for k, v in m["pass"].items() if k not in ("c8", "c9"))), "截面解释力比": round(m["c1_xs_ratio"], 3), "截面解释比例": round(m["xs_r2_four"], 4),
            "宽基": round(m["c2_broad_median"], 3), "行业": round(m["c3_sw_median"], 3), "残差稳定(变异系数)": round(m["c4_resid_cv"], 3), "最大两两相关": round(m["c5_max_pair_corr"], 2),
            "行业归属": f"{m['c6_industry_hits']}/{n_ind}", "阶段命中": f"{m['c7_stage_hit']}/{m['c7_stage_total']}", "阶段命中率": round(m["c7_stage_rate"], 3), "残差市值占比": round(m["resid_mv_share_mean"], 3),
            **{f"宽基:{k}": v for k, v in m["broad"].items()}}


TB = pd.DataFrame([line("四风格", m4, 6), line("五风格 (加国家风格)", m5, 8)])
TB.to_csv(OUT / "five_vs_four.csv", index=False, encoding="utf-8")
summ = {"definition": "国家风格: 制造业范围内, 境外收入规模 + 占用上下游资金净额 + 占用上下游资金占收入, 三项等权 (各自范围内排序标准化); 取得分最高 10%, 流通市值平方根加权",
        "compare": TB.to_dict("records"), "pass4": m4["pass"], "pass5": m5["pass"], "pair_corr5": m5["pair_corr"], "industry5": m5["industry"], "stage_miss5": m5["stage_miss"], "stage_miss4": m4["stage_miss"],
        "perf5": m5["perf"], "nation_top_industries": {SW.get(int(c), str(int(c))): round(float(v), 3) for c, v in cp.head(8).items()}, "nation_mcap_pct": float(np.mean(pct)),
        "nation_n": int(np.mean([len(p) for p in r5["picks"]["nation"]]))}
(OUT / "r13_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
print(TB.T.to_string())
print("通过(四):", m4["pass"], "\n通过(五):", m5["pass"])
print("两两相关(五):", m5["pair_corr"])
print("行业归属(五):", json.dumps(m5["industry"], ensure_ascii=False))
print("未命中(四):", m4["stage_miss"], "\n未命中(五):", m5["stage_miss"])
print("表现(五):", json.dumps(m5["perf"], ensure_ascii=False))
print("国家风格成分:", summ["nation_top_industries"], "市值分位", round(summ["nation_mcap_pct"], 2))
print("DONE")
