"""r3: 第三轮 (SPEC.4.8, 0.3.0 事前登记)。低波红利 4 种 × 成长 3 种 = 12 个候选, 普通选股; 按事前规则取舍;
在选定描述符上做 选股比例 × 加权 的稳健性; 长周期锚的描述性检验。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

OUT = L.PROJ / "rounds" / "r3" / "results"
OUT.mkdir(parents=True, exist_ok=True)
P = L.build_cache()
E = L.Engine(P)
one = L._one
LVD = {"A0": one("L1", "L7", "L2", "L3"), "A1": one("L1", "L7", "L2"), "A2": one("L1", "L7", "L2", "L3", "L4", "L5"), "A3": one("L1", "L7", "L2", "L4", "L5")}
GRO = {"B0": one("G3", "G4", "G5", "G7", "G9"), "B1": one("G3", "G4", "G5", "G7", "G9", "G8"), "B2": one("G3", "G4", "G5", "G7", "G9", "G8", "G6")}
FIX = {"micro": one("M1", "M2", "M3"), "valq": one("V1", "V2", "V3", "V7", "V8")}
zc: dict = {}
rows, full, keep = [], {}, {}
for a, la in LVD.items():
    for b, gb in GRO.items():
        S = L.style_scores(P, {"lvd": la, **FIX, "growth": gb}, zc)
        r = E.evaluate(S, "ind")
        m, name = r["metrics"], f"{a}-{b}"
        full[name], keep[name] = m, (S, r)
        rows.append({"候选": name, "硬判据通过(7项)": int(sum(v for k, v in m["pass"].items() if k not in ("c8", "c9"))),
                     "1截面解释力比": round(m["c1_xs_ratio"], 3), "2宽基": round(m["c2_broad_median"], 3), "3行业": round(m["c3_sw_median"], 3),
                     "5最大相关": round(m["c5_max_pair_corr"], 2), "低波红利×成长": m["pair_corr"]["低波红利×成长"], "6行业归属": m["c6_industry_hits"],
                     "7阶段命中": m["c7_stage_hit"], "低波红利超额": m["perf"]["低波红利"]["年化超额"], "成长超额": m["perf"]["成长"]["年化超额"],
                     "红利低波锚": m["anchors"]["低波红利"].get("中证红利低波"), "创业板锚": m["anchors"]["成长"].get("创业板指")})
        print(rows[-1], flush=True)
T = pd.DataFrame(rows)
base = T[T["候选"] == "A0-B0"].iloc[0]
T["规则1_解释度持平"] = (T["1截面解释力比"] >= base["1截面解释力比"] - 0.01) & (T["2宽基"] >= base["2宽基"] - 0.01)
T["规则2_相关下降"] = T["低波红利×成长"].abs() < abs(base["低波红利×成长"])
T["规则3_归属与阶段"] = (T["6行业归属"] >= base["6行业归属"] - 1) & (T["7阶段命中"] >= base["7阶段命中"] - 1)
T["采纳资格"] = T[["规则1_解释度持平", "规则2_相关下降", "规则3_归属与阶段"]].all(axis=1)
T.to_csv(OUT / "candidates_table.csv", index=False, encoding="utf-8")
elig = T[T["采纳资格"]]
winner = elig.loc[elig["低波红利×成长"].abs().idxmin(), "候选"] if len(elig) else "A0-B0"
print("\n" + T.to_string(index=False))
print("\n按事前规则选定:", winner, "(有资格的候选:", list(elig["候选"]), ")")

# ── 选股比例 × 加权 的稳健性 (在选定描述符上) ──
S, r0 = keep[winner]
rob = []
for pct in (0.05, 0.10, 0.20):
    picks = {s: E.picks(S[s], pct=pct) for s in L.STYLES}
    for wt in ("sqrt_mv", "equal"):
        idx = pd.DataFrame({s: E.index(picks[s], wt) for s in L.STYLES})
        ex_m = E._period(idx, "ME").sub(E.bench_m, axis=0)
        ts = E.ts_r2(E._period(idx, "W-FRI").sub(E.ref_w, axis=0).dropna())
        sh = tot = 0
        for i, a_, b_, win, lose in L.STAGES:
            bc = float((1 + E.bench.loc[a_:b_]).prod() - 1)
            exs = {s: float((1 + idx[s].loc[a_:b_]).prod() - 1) - bc for s in L.STYLES}
            sh += sum(exs[s] > 0 for s in win) + sum(exs[s] < 0 for s in lose); tot += len(win) + len(lose)
        pc = ex_m.corr()
        rob.append({"选股比例": f"{int(pct * 100)}%", "加权": {"sqrt_mv": "流通市值平方根", "equal": "等权"}[wt], "宽基": round(float(pd.Series(ts["broad"]).median()), 2),
                    "行业": round(float(pd.Series(ts["sw1"]).median()), 2), "最大相关": round(float(pc.where(~np.eye(4, dtype=bool)).abs().max().max()), 2),
                    "低波红利×成长": round(float(pc.loc["lvd", "growth"]), 2), "阶段命中": f"{sh}/{tot}",
                    **{f"{L.CN[s]}超额": round(float((np.log1p(E._period(idx[s], 'ME')) - np.log1p(E.bench_m)).mean() * 1200), 1) for s in L.STYLES}})
RB = pd.DataFrame(rob)
RB.to_csv(OUT / "robustness_pct_weight.csv", index=False, encoding="utf-8")
print("\n" + RB.to_string(index=False))

# ── 长周期锚: 各风格逐年基本面累积 vs 宏观量增速 ──
from quant_core.matrix import MatrixAdapter  # noqa: E402

A = MatrixAdapter()


def mload(n):
    d = A.get_matrix("mkt_cn_macro_edb_" + n)
    if d.index.nlevels > 1:
        d = d.droplevel([x for x in d.index.names if x != "biz_date"])
    d = d[d.index.notna()].sort_index()
    return d[~d.index.duplicated(keep="last")]


dl, lr = P["dlnpb"].values, np.log1p(P["ret"].values)
yr = pd.Index([d.year for d in P["entry"]])
acc = {}
for s in L.STYLES + ["all"]:
    v_, r_ = [], []
    for k in range(len(P["sig"])):
        p_ = r0["picks"][s][k] if s != "all" else np.flatnonzero(E.univ[k])
        w = np.sqrt(E.mv[k, p_]); ok = ~np.isnan(dl[k, p_]) & ~np.isnan(lr[k, p_])
        if not ok.any():
            v_.append(np.nan); r_.append(np.nan); continue
        w = w[ok] / w[ok].sum()
        v_.append(float((dl[k, p_][ok] * w).sum())); r_.append(float((lr[k, p_][ok] * w).sum()))
    d = pd.DataFrame({"ret": r_, "val": v_}, index=yr).groupby(level=0).sum(min_count=10)
    acc[L.CN.get(s, "全域")] = (d["ret"] - d["val"]) * 100
ACC = pd.DataFrame(acc).loc[2010:2025]
gdp = mload("gdp_1q_indicator")["nominal_gdp"].dropna(); ga = gdp.groupby(gdp.index.year).sum()
odc = mload("odc_bs_1m_indicator")["total_assets"].dropna(); oy = odc[odc.index.month == 12]; oy.index = oy.index.year
ex = mload("activity_1m_indicator")["exports"].dropna(); ea = ex.groupby(ex.index.year).sum()
MAC = pd.DataFrame({"名义GDP": ga.pct_change() * 100, "银行体系总资产": oy.pct_change() * 100, "出口(美元)": ea.pct_change() * 100}).loc[2010:2025]
pd.concat([ACC.add_prefix("基本面累积_"), MAC.add_prefix("增速_")], axis=1).round(1).to_csv(OUT / "long_run_anchor_yearly.csv", encoding="utf-8")
anchor = {"年均_基本面累积%": ACC.mean().round(1).to_dict(), "年均_宏观增速%": MAC.mean().round(1).to_dict(),
          "逐年相关(16年)": {c: {m: round(float(ACC[c].corr(MAC[m])), 2) for m in MAC.columns} for c in ACC.columns},
          "前8年与后8年均值": {c: [round(float(ACC[c].loc[:2017].mean()), 1), round(float(ACC[c].loc[2018:].mean()), 1)] for c in ACC.columns} |
                         {m: [round(float(MAC[m].loc[:2017].mean()), 1), round(float(MAC[m].loc[2018:].mean()), 1)] for m in MAC.columns}}
print("\n" + json.dumps(anchor, ensure_ascii=False, indent=1))
(OUT / "r3_summary.json").write_text(json.dumps({"winner": winner, "eligible": list(elig["候选"]), "candidates": full, "anchor": anchor}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
r0["idx"].assign(bench=E.bench).to_csv(OUT / f"index_ret_daily_{winner}.csv", encoding="utf-8")
