"""r14 (SPEC.4.43): 五风格在「两头分开」口径下的七项判据 (门槛不变) 与配套产物。
旧口径 = 五个得分 / 五条风格指数; 新口径 = 五个风格各两头 (十项) / 五条风格指数 + 五条反面指数。风格定义、风格指数不动。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402

OUT, K0 = L.PROJ / "rounds" / "r14" / "results", 36
OUT.mkdir(parents=True, exist_ok=True)
P = L.build_cache()
S5, _ = N.five_style(P)
FIVE = list(L.STYLES)
sig, cols, days = P["sig"], P["cols"], P["days"]


def slice_panel(k0):
    Q = dict(P)
    for key in ("sig", "entry", "exit"):
        Q[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Q


E = L.Engine(slice_panel(K0))
So = {s: S5[s].iloc[K0:] for s in FIVE}
old = E.evaluate(So, "ind"); m = old["metrics"]; idx = old["idx"]
# ① ④ 截面: 两头分开
expo2 = {f"{s}_{h}": (So[s].clip(upper=0) if h == "neg" else So[s].clip(lower=0)) for s in FIVE for h in ("neg", "pos")}
r_new, r_barra = E.xs_r2(expo2)
r_old, _ = E.xs_r2(So)
resid_new = (1 - r_new).rolling(36).mean().dropna()
pd.DataFrame({"五个得分": r_old, "两头分开": r_new, "Barra 十个": r_barra}).round(5).to_csv(OUT / "xs_r2_monthly.csv", encoding="utf-8")
# ② ③ 时序: 加反面指数
anti = pd.DataFrame({f"anti_{s}": E.index(E.picks(-So[s])) for s in FIVE})
both = idx.join(anti)
ts_old = E.ts_r2(E._period(idx, "W-FRI").sub(E.ref_w, axis=0).dropna())
ts_new = E.ts_r2(E._period(both, "W-FRI").sub(E.ref_w, axis=0).dropna())
b_old, b_new, s_old, s_new = pd.Series(ts_old["broad"]), pd.Series(ts_new["broad"]), pd.Series(ts_old["sw1"]), pd.Series(ts_new["sw1"])
two = json.loads((N.R13 / "two_ends_summary.json").read_text(encoding="utf-8"))            # 纯因子收益口径下风格一头之间的相关 (r13f)
pc_pure = two["pairwise_corr"]["五个风格一头 (U2 里的, 反面一头另算)"]
exm = E._period(both, "ME").sub(E.bench_m, axis=0).dropna()
pc10 = exm.corr(); pc10v = pc10.where(~np.eye(len(pc10), dtype=bool)).abs()
i_, j_ = np.unravel_index(np.nanargmax(pc10v.values), pc10v.shape)
new = {"c1": float(r_new.mean() / r_barra.mean()), "xs": float(r_new.mean()), "xs_barra": float(r_barra.mean()), "c2": float(b_new.median()), "c3": float(s_new.median()),
       "c4": float(resid_new.std() / resid_new.mean()), "c5": m["c5_max_pair_corr"], "c6": m["c6_industry_hits"], "c7": m["c7_stage_rate"]}
passed_new = {"c1": new["c1"] >= 0.6, "c2": new["c2"] >= 0.7, "c3": new["c3"] >= 0.3, "c4": new["c4"] <= 0.25, "c5": new["c5"] <= 0.7, "c6": new["c6"] == len(L.PRIOR_IND), "c7": new["c7"] >= 0.8}
passed_old = {k: bool(v) for k, v in m["pass"].items() if k not in ("c8", "c9")}
four = pd.read_csv(N.R13 / "five_vs_four.csv").iloc[0]
NAMES = {"c1": "① 截面解释力比 (风格 ÷ Barra 十个) ≥ 0.6", "c2": "② 宽基周超额解释比例中位 ≥ 0.7", "c3": "③ 行业周超额解释比例中位 ≥ 0.3", "c4": "④ 残差稳定 (变异系数) ≤ 0.25",
         "c5": "⑤ 风格指数月超额两两相关最大绝对值 ≤ 0.7", "c6": "⑥ 行业归属全部命中", "c7": "⑦ 先验阶段命中率 ≥ 80%"}
old_v = {"c1": m["c1_xs_ratio"], "c2": m["c2_broad_median"], "c3": m["c3_sw_median"], "c4": m["c4_resid_cv"], "c5": m["c5_max_pair_corr"], "c6": f"{m['c6_industry_hits']}/{len(L.PRIOR_IND)}",
         "c7": f"{m['c7_stage_hit']}/{m['c7_stage_total']} ({m['c7_stage_rate']:.1%})"}
new_v = {**{k: new[k] for k in ("c1", "c2", "c3", "c4", "c5")}, "c6": old_v["c6"], "c7": old_v["c7"]}
four_v = {"c1": four["截面解释力比"], "c2": four["宽基"], "c3": four["行业"], "c4": four["残差稳定(变异系数)"], "c5": four["最大两两相关"], "c6": four["行业归属"], "c7": f"{four['阶段命中']} ({four['阶段命中率']:.1%})"}
TB = pd.DataFrame([{"判据": NAMES[k], "四风格 (旧口径)": four_v[k], "五风格 (旧口径)": old_v[k], "五风格 (两头分开)": new_v[k], "旧口径是否通过": passed_old[k], "新口径是否通过": bool(passed_new[k])} for k in NAMES])
TB.to_csv(OUT / "criteria_old_vs_new.csv", index=False, encoding="utf-8")
broad_tab = pd.DataFrame({"五条风格指数": b_old, "五条 + 五条反面指数": b_new}).rename(index=L.BROAD)
broad_tab.round(3).to_csv(OUT / "broad_by_index.csv", encoding="utf-8")
SWN = {801010: "农林牧渔", 801030: "基础化工", 801040: "钢铁", 801050: "有色金属", 801080: "电子", 801110: "家用电器", 801120: "食品饮料", 801130: "纺织服饰", 801140: "轻工制造", 801150: "医药生物", 801160: "公用事业",
       801170: "交通运输", 801180: "房地产", 801200: "商贸零售", 801210: "社会服务", 801230: "综合", 801710: "建筑材料", 801720: "建筑装饰", 801730: "电力设备", 801740: "国防军工", 801750: "计算机", 801760: "传媒",
       801770: "通信", 801780: "银行", 801790: "非银金融", 801880: "汽车", 801890: "机械设备", 801950: "煤炭", 801960: "石油石化", 801970: "环保", 801980: "美容护理"}
sw_tab = pd.DataFrame({"五条风格指数": s_old, "五条 + 五条反面指数": s_new})
sw_tab.index = [SWN.get(int(c.split(".")[0]), c) for c in sw_tab.index]
sw_tab["提高"] = sw_tab.iloc[:, 1] - sw_tab.iloc[:, 0]
sw_tab.sort_values("提高", ascending=False).round(3).to_csv(OUT / "industry_by_index.csv", encoding="utf-8")

# ── 配套产物 (全样本): 五条反面指数的日收益; 滚动解释比例 (多头指数口径) ──
Ef = L.Engine(P)
anti_f = pd.DataFrame({f"anti_{s}": Ef.index(Ef.picks(-S5[s])) for s in FIVE})
anti_f.assign(bench=Ef.bench).to_csv(OUT / "style_anti_index_ret_daily.csv", encoding="utf-8")
WIN, STEP = 156, 4


def rolling(df, codes):
    ex = E._period(df, "W-FRI").sub(E.ref_w, axis=0).dropna(); di = ex.index; X = ex.values
    Yd = {c: (E.idx_w[c] - E.ref_w).reindex(di).values for c in codes if c in E.idx_w.columns}
    out = []
    ends = list(range(WIN, len(di) + 1, STEP))
    for e in ends:
        v = []
        for c, y in Yd.items():
            ys, Xs = y[e - WIN:e], X[e - WIN:e]; mm = ~np.isnan(ys)
            if mm.sum() < 60:
                continue
            Xm = np.hstack([np.ones((int(mm.sum()), 1)), Xs[mm]]); b, *_ = np.linalg.lstsq(Xm, ys[mm], rcond=None)
            v.append(1 - (ys[mm] - Xm @ b).var() / ys[mm].var())
        out.append(np.nanmedian(v))
    return pd.Series(out, index=di[[e - 1 for e in ends]])


BR, SW = list(L.BROAD), [f"{c}.INDX" for c in P["sw_codes"]]
ROLL = pd.DataFrame({"宽基: 五条风格指数": rolling(idx, BR), "宽基: 五条 + 五条反面指数": rolling(both, BR), "行业: 五条风格指数": rolling(idx, SW), "行业: 五条 + 五条反面指数": rolling(both, SW)})
ROLL.round(4).to_csv(OUT / "rolling_long_only.csv", encoding="utf-8")
anti_perf = {}
for s in FIVE:
    lx = np.log1p(E._period(anti[f"anti_{s}"], "ME")) - np.log1p(E.bench_m); nav = np.exp(lx.dropna().cumsum())
    anti_perf[L.CN[s]] = {"反面指数年化超额%": round(float(lx.mean() * 1200), 1), "反面指数超额最大回撤%": round(float((nav / nav.cummax() - 1).min() * 100), 1), "风格指数年化超额%": m["perf"][L.CN[s]]["年化超额"],
                          "与本风格指数月超额相关": round(float(exm[f"anti_{s}"].corr(exm[s])), 2)}
summ = {"criteria": TB.to_dict("records"), "n_pass_old": int(sum(passed_old.values())), "n_pass_new": int(sum(passed_new.values())), "xs_r2_pct": {"五个得分": float(r_old.mean() * 100), "两头分开": float(r_new.mean() * 100), "Barra 十个": float(r_barra.mean() * 100)},
        "pair_corr_five_index": m["pair_corr"], "pair_corr_pure_factor_style_ends": pc_pure, "pair_corr_ten_index_max": {"最大绝对值": float(pc10v.values[i_, j_]), "是哪两条": [pc10.index[i_], pc10.columns[j_]]},
        "broad": broad_tab.round(3).to_dict(), "industry": m["industry"], "stage_miss": m["stage_miss"], "anti_perf": anti_perf, "rolling_latest": ROLL.iloc[-1].round(3).to_dict(), "rolling_min": ROLL.min().round(3).to_dict()}
(OUT / "r14_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 30)
print(TB.to_string(index=False))
print("通过: 旧", summ["n_pass_old"], "新", summ["n_pass_new"])
print("截面解释比例%:", {k: round(v, 2) for k, v in summ["xs_r2_pct"].items()})
print(broad_tab.round(3).to_string())
print(sw_tab.sort_values("提高", ascending=False).round(3).to_string())
print("风格指数两两相关:", m["pair_corr"]); print("纯因子口径风格一头:", pc_pure); print("十条指数最大:", summ["pair_corr_ten_index_max"])
print("反面指数:", json.dumps(anti_perf, ensure_ascii=False)); print("滚动:", summ["rolling_latest"], summ["rolling_min"])
print("DONE")
