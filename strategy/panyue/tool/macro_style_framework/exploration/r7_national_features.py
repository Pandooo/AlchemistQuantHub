"""r7 (SPEC.4.12): 沿「国家」维度补充特征 —— 制造能力、上下游话语权、能耗代理共 13 个候选, 在制造业内检验不重叠 / 归属 / 独立性,
入选的与境外收入规模 (N0) 合成, 判定是否增强了该风格的解释能力; 另报安慰剂 (制造业市值最大) 与剔除市值后的合成。复用 r5 的口径。"""
from __future__ import annotations

import json
import pickle
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r5_exports as R  # noqa: E402

L, A, P, E, Eo, sig, cols, U, MV, RET, ind, T, K0, STY, CN, SV, WT, XB, SW = R.L, R.A, R.P, R.E, R.Eo, R.sig, R.cols, R.U, R.MV, R.RET, R.ind, R.T, R.K0, R.STY, R.CN, R.SV, R.WT, R.XB, R.SW
OUT = Path(__file__).resolve().parents[1] / "rounds" / "r7" / "results"
OUT.mkdir(parents=True, exist_ok=True)
R6 = Path(__file__).resolve().parents[1] / "rounds" / "r6" / "results"
MANU = [801080, 801730, 801890, 801880, 801110, 801030, 801140, 801130, 801740, 801770, 801150, 801050, 801040, 801710, 801070, 801090, 801100, 801060]
STAGES = [("2018-03-01", "2018-12-31", -1), ("2020-07-01", "2021-09-30", 1), ("2023-11-01", "2024-05-31", 1)]
FCN = {"N0": "境外收入规模", "F1": "固定资产规模", "F2": "员工人数", "F3": "资本开支规模", "F4": "研发费用规模", "F5": "人均创收", "F6": "固定资产周转", "F7": "占用上下游资金净额",
       "F8": "占用上下游资金占收入", "F9": "应付账款周转天数", "F10": "客户分散", "F11": "供应商分散", "F12": "折旧规模 (耗电代理)", "F13": "设备密集度 (耗电强度代理)"}
DIM = {"N0": "基准", "F1": "制造能力", "F2": "制造能力", "F3": "制造能力", "F4": "制造能力", "F5": "制造能力", "F6": "制造能力", "F7": "上下游话语权", "F8": "上下游话语权",
       "F9": "上下游话语权", "F10": "上下游话语权", "F11": "上下游话语权", "F12": "能耗代理", "F13": "能耗代理"}


def build_features():
    f = OUT / "features.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    RQ, G = "ricequant_cn_eq_stock_", "gild_cn_eq_stock_"
    src = {"nfa": RQ + "fin_bs_all_net_fixed_assets", "cip": RQ + "fin_bs_all_construction_in_progress", "ta": RQ + "fin_bs_all_total_assets", "ap": RQ + "fin_bs_all_accts_payable",
           "np_": RQ + "fin_bs_all_notes_payable", "adv": RQ + "fin_bs_all_advance_from_customers", "cl": RQ + "fin_bs_all_contract_liabilities", "bar": RQ + "fin_bs_all_bill_accts_receivable",
           "ar": RQ + "fin_bs_all_net_accts_receivable", "br": RQ + "fin_bs_all_bill_receivable", "pre": RQ + "fin_bs_all_prepayment", "rev": RQ + "fin_is_all_revenue",
           "cogs": RQ + "fin_is_all_cost_of_goods_sold", "rnd": RQ + "fin_is_all_r_n_d", "dep": RQ + "fin_cf_all_fixed_asset_depreciation", "capex": G + "fininfo_cf_pit_fixintanotherassetacquicash",
           "staff": RQ + "staff_pit_staff_count", "cust": G + "suppcust_pit_top5_customer_ratio", "supp": G + "suppcust_pit_top5_supplier_ratio"}
    S_ = {k: L._AsOf(A, n, cols) for k, n in src.items()}
    out = {k: [] for k in FCN if k != "N0"}
    nz = np.nan_to_num
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T_ in sig:
            C = {k: s.advance(T_) for k, s in S_.items()}
            g = int(np.flatnonzero((~np.isnan(C["ta"])).any(axis=1)).max())
            r6, r8 = list(range(g - 5, g + 1)), list(range(g - 7, g + 1))
            has = ~np.isnan(C["ta"])
            nfa, ta = C["nfa"][r6], np.where(C["ta"][r6] > 0, C["ta"][r6], np.nan)
            rev, cogs = L._ttm_rows(C["rev"], r6), L._ttm_rows(C["cogs"], r6)
            revp, cogsp = np.where(rev > 0, rev, np.nan), np.where(cogs > 0, cogs, np.nan)
            ap = np.where(has, nz(C["ap"]) + nz(C["np_"]), np.nan)[r6]
            adv = np.where(has, nz(C["adv"]) + nz(C["cl"]), np.nan)[r6]
            ar = np.where(~np.isnan(C["bar"]), C["bar"], np.where(has, nz(C["ar"]) + nz(C["br"]), np.nan))[r6]
            net = ap + adv - ar - np.where(has, nz(C["pre"]), np.nan)[r6]
            staff = L._lastvalid(C["staff"][r8])
            out["F1"].append(L._lastvalid(nfa + nz(C["cip"][r6])))
            out["F2"].append(staff)
            out["F3"].append(L._lastvalid(L._ttm_rows(C["capex"], r6)))
            out["F4"].append(L._lastvalid(L._ttm_rows(np.where(~np.isnan(C["rev"]), nz(C["rnd"]), np.nan), r6)))
            out["F5"].append(L._lastvalid(revp) / np.where(staff > 0, staff, np.nan))
            out["F6"].append(L._lastvalid(revp / np.where(nfa > 0, nfa, np.nan)))
            out["F7"].append(L._lastvalid(net)); out["F8"].append(L._lastvalid(net / revp)); out["F9"].append(L._lastvalid(ap / cogsp * 365))
            out["F10"].append(-L._lastvalid(C["cust"][r8])); out["F11"].append(-L._lastvalid(C["supp"][r8]))
            out["F12"].append(L._lastvalid(L._ttm_rows(C["dep"], r8))); out["F13"].append(L._lastvalid(nfa / ta))
    Fs = {k: np.where(np.isfinite(np.array(v, dtype="float64")), np.array(v, dtype="float64"), np.nan) for k, v in out.items()}
    f.write_bytes(pickle.dumps(Fs, protocol=4))
    return Fs


F = build_features()
manuU = np.isin(ind, MANU) & U
F["N0"] = np.where(manuU, np.nan_to_num(pd.read_parquet(R6 / "overseas_income_annualized_sig.parquet").values.astype(float)), np.nan)
Z = {k: R.rank_z(np.where(manuU, v, np.nan), manuU) for k, v in F.items()}             # 制造业内排序标准化, 缺失保持缺失
zmv = R.rank_z(np.where(manuU, MV, np.nan), manuU)
idx4 = pd.DataFrame({s: Eo.index(Eo.picks(R.S[s].iloc[K0:])) for s in STY})
ex4 = Eo._period(idx4, "ME").sub(Eo.bench_m, axis=0).dropna()
ts4 = Eo.ts_r2(Eo._period(idx4, "W-FRI").sub(Eo.ref_w, axis=0).dropna())
Xr4 = np.column_stack([np.ones(len(ex4)), ex4[STY].values])


def xcorr(a, b):
    out = []
    for t in range(K0, T):
        m = manuU[t] & ~np.isnan(a[t]) & ~np.isnan(b[t])
        out.append(np.corrcoef(a[t][m], b[t][m])[0, 1] if m.sum() > 100 else np.nan)
    return float(np.nanmean(out))


def light(sc):
    """指数层面的轻量评估: 被四风格解释的比例 / 领先出口一季 / 先验阶段 / 超额。"""
    df = pd.DataFrame(np.where(manuU, sc, np.nan), index=sig, columns=cols)
    idx5 = Eo.index(Eo.picks(df.iloc[K0:]))
    em = (Eo._period(idx5, "ME") - Eo.bench_m).reindex(ex4.index)
    b, *_ = np.linalg.lstsq(Xr4, em.values, rcond=None); res = em.values - Xr4 @ b
    full = E.index(E.picks(df))
    q = (np.log1p((1 + full).groupby(pd.Grouper(freq="QE")).prod() - 1) - np.log1p((1 + E.bench).groupby(pd.Grouper(freq="QE")).prod() - 1)).loc["2010-03-31":"2026-06-30"]
    l0, l1 = R.leadlag(q, R.MQ["出口同比"], 0), R.leadlag(q, R.MQ["出口同比"], 1)
    st = [float((1 + full.loc[a:b_]).prod() - (1 + E.bench.loc[a:b_]).prod()) for a, b_, _ in STAGES]
    return {"idx": idx5, "em": em, "span": float(1 - res.var() / em.values.var()), "load": {CN[s]: float(b[i + 1]) for i, s in enumerate(STY)}, "l0": l0, "l1": l1,
            "stages": st, "hits": int(sum(np.sign(v) == sg for v, (_, _, sg) in zip(st, STAGES))), "ann": float((np.log1p(Eo._period(idx5, "ME")) - np.log1p(Eo.bench_m)).dropna().mean() * 1200),
            "te": float(em.std() * np.sqrt(12) * 100), "df": df}


base = light(F["N0"])
rows = []
for k in FCN:
    lt = base if k == "N0" else light(F[k])
    cs = {s: xcorr(Z[k], SV[s]) for s in STY}
    cn0 = 1.0 if k == "N0" else xcorr(Z[k], Z["N0"])
    a_ = bool(max(abs(v) for v in cs.values()) < 0.3); b_ = bool(cn0 > 0 and cn0 > max(cs.values())); c_ = bool(lt["span"] < 0.5)
    rows.append({"编号": k, "维度": DIM[k], "特征": FCN[k], "覆盖率(制造业内)": float(np.mean([(~np.isnan(F[k][t]) & manuU[t]).sum() / manuU[t].sum() for t in range(K0, T)])),
                 **{f"与{CN[s]}得分相关": cs[s] for s in STY}, "与境外收入规模相关": cn0, "与流通市值相关": xcorr(Z[k], zmv),
                 "单独成指数: 四风格解释比例": lt["span"], "与N0指数月超额相关": float(lt["em"].corr(base["em"])), "领先出口一季": lt["l1"]["corr"], "领先t": lt["l1"]["t"],
                 "先验命中": lt["hits"], "年化超额%": lt["ann"], "a 不重叠": a_, "b 归属": b_, "c 独立": c_, "入选": bool(a_ and b_ and c_) if k != "N0" else True})
    print(f"[feat] {k} {FCN[k]}: 不重叠 {a_} 归属 {b_} 独立 {c_} | 解释比例 {lt['span']:.2f} | 与N0 {cn0:+.2f} | 与市值 {rows[-1]['与流通市值相关']:+.2f}", flush=True)
FT = pd.DataFrame(rows).set_index("编号")
FT.round(3).to_csv(OUT / "feature_study.csv", encoding="utf-8")
adm = [k for k in FT.index if k != "N0" and bool(FT.at[k, "入选"])]
print("入选:", [FCN[k] for k in adm], flush=True)


def comp(keys, neutral=False):
    zs = []
    for k in keys:
        z = Z[k].copy()
        if neutral:                                    # 对流通市值的排序回归取残差
            for t in range(T):
                m = manuU[t] & ~np.isnan(z[t]) & ~np.isnan(zmv[t])
                if m.sum() > 50:
                    bb = np.polyfit(zmv[t][m], z[t][m], 1); z[t][m] = z[t][m] - np.polyval(bb, zmv[t][m])
        zs.append(np.nan_to_num(z))
    return np.where(manuU, np.mean(zs, axis=0), np.nan)


def full_eval(name, sc):
    lt = light(sc)
    df = lt["df"]
    z = np.where(U, np.nan_to_num(R.rank_z(df.values, U)), np.nan); xr = []
    for t in range(K0, T):
        ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(WT[t]) & np.all([~np.isnan(SV[s][t]) for s in STY], axis=0) & ~np.isnan(XB[t]).any(axis=1)
        y, w, one = RET[t][ok], WT[t][ok], np.ones((int(ok.sum()), 1))
        X4 = np.column_stack([SV[s][t][ok] for s in STY])
        xr.append((R.wls_r2(y, np.hstack([one, X4]), w), R.wls_r2(y, np.hstack([one, X4, z[t][ok][:, None]]), w), R.wls_r2(y, np.hstack([one, XB[t][ok]]), w)))
    xr = np.array(xr)
    ts5 = Eo.ts_r2(Eo._period(idx4.assign(n5=lt["idx"]), "W-FRI").sub(Eo.ref_w, axis=0).dropna())
    picks = Eo.picks(df.iloc[K0:]); pct, cp = [], []
    for j, p in enumerate(picks):
        t = K0 + j; w = np.sqrt(MV[t, p]); w = w / w.sum()
        pct.append(float((pd.Series(MV[t]).where(U[t]).rank(pct=True).values[p] * w).sum())); cp.append(pd.Series(w).groupby(ind[t, p]).sum())
    cp = pd.DataFrame(cp).fillna(0).mean().sort_values(ascending=False)
    return {"版本": name, "四风格解释比例": lt["span"], **{f"载荷 {k}": v for k, v in lt["load"].items()}, "对出口: 同季": lt["l0"]["corr"], "同季t": lt["l0"]["t"], "对出口: 市场领先一季": lt["l1"]["corr"], "领先t": lt["l1"]["t"],
            "先验阶段(2018 / 2020–21 / 2023–24)%": " / ".join(f"{v * 100:+.1f}" for v in lt["stages"]), "先验命中": lt["hits"], "年化超额%": lt["ann"], "超额年化波动%": lt["te"],
            "截面解释力比: 加入后": float(xr[:, 1].mean() / xr[:, 2].mean()), "宽基: 加入后": float(pd.Series(ts5["broad"]).median()), "行业: 加入后": float(pd.Series(ts5["sw1"]).median()),
            "沪深300": float(ts5["broad"]["000300.XSHG"]), "中证500": float(ts5["broad"]["000905.XSHG"]), "中证1000": float(ts5["broad"]["000852.XSHG"]), "创业板指": float(ts5["broad"]["399006.XSHE"]),
            "成分市值分位": float(np.mean(pct)), "前四大行业": "、".join(f"{SW.get(int(c), int(c))} {v * 100:.0f}%" for c, v in cp.head(4).items()),
            "与N0指数月超额相关": float(lt["em"].corr(base["em"])), "_idx": lt["idx"], "_ratio4": float(xr[:, 0].mean() / xr[:, 2].mean())}


VERS = {"N0 境外收入规模 (基准)": F["N0"], "合成: N0 + 入选特征": comp(["N0"] + adm), "合成, 剔除市值后": comp(["N0"] + adm, neutral=True), "N0, 剔除市值后": comp(["N0"], neutral=True),
        "安慰剂: 制造业内流通市值最大": np.where(manuU, MV, np.nan)}
ev = []
for nm, sc in VERS.items():
    ev.append(full_eval(nm, sc)); print(f"[full] {nm}: 解释比例 {ev[-1]['四风格解释比例']:.2f} | 宽基 {ev[-1]['宽基: 加入后']:.3f} | 领先出口 {ev[-1]['对出口: 市场领先一季']:+.2f}", flush=True)
NAVS = {e["版本"]: (1 + e["_idx"]).cumprod() / (1 + Eo.bench).cumprod() for e in ev}
ratio4 = ev[0]["_ratio4"]
EV = pd.DataFrame([{k: v for k, v in e.items() if not k.startswith("_")} for e in ev]).set_index("版本")
EV.round(4).to_csv(OUT / "composite_eval.csv", encoding="utf-8")
b0, c0 = EV.iloc[0], EV.iloc[1]
keep3 = bool(c0["截面解释力比: 加入后"] >= b0["截面解释力比: 加入后"] and c0["宽基: 加入后"] >= b0["宽基: 加入后"] and c0["行业: 加入后"] >= b0["行业: 加入后"])
up1 = bool(max(c0["截面解释力比: 加入后"] - b0["截面解释力比: 加入后"], c0["宽基: 加入后"] - b0["宽基: 加入后"], c0["行业: 加入后"] - b0["行业: 加入后"]) >= 0.005)
verdict = {"三项都不低于基准": keep3, "至少一项高 0.005": up1, "四风格解释比例 < 0.5": bool(c0["四风格解释比例"] < 0.5), "领先出口不低于基准减 0.03": bool(c0["对出口: 市场领先一季"] >= b0["对出口: 市场领先一季"] - 0.03),
           "先验阶段 3/3": bool(c0["先验命中"] == 3)}
verdict["增强成立"] = bool(all(verdict.values()))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 2, figsize=(15, 9.8))
ax = axes[0, 0]
fo = FT.drop(index="N0")
colmap = {"制造能力": "#2a78d6", "上下游话语权": "#eb6834", "能耗代理": "#1baf7a"}
ax.scatter(fo["与境外收入规模相关"], fo["单独成指数: 四风格解释比例"], s=70, c=[colmap[d] for d in fo["维度"]], edgecolor=["#14181d" if v else "none" for v in fo["入选"]], linewidth=1.6, zorder=3)
for k, r in fo.iterrows():
    off = {"F8": (-6, -13), "F4": (6, 6), "F1": (-58, 8), "F12": (6, -12), "F3": (-62, -4), "F2": (-48, 6), "F13": (-52, 6), "F11": (6, -12)}.get(k, (6, 4))
    ax.annotate(r["特征"].split(" (")[0], (r["与境外收入规模相关"], r["单独成指数: 四风格解释比例"]), xytext=off, textcoords="offset points", fontsize=8)
ax.axhline(0.5, color="#14181d", lw=1, ls="--"); ax.axvline(0, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25)
for d, c in colmap.items():
    ax.scatter([], [], c=c, s=60, label=d)
ax.scatter([], [], facecolor="white", edgecolor="#14181d", s=60, linewidth=1.6, label="黑边 = 入选")
ax.legend(fontsize=8.5, frameon=False, loc="upper right")
ax.set_xlabel("与境外收入规模的截面相关 (制造业内)", fontsize=9); ax.set_ylabel("单独成指数时, 四风格对它的解释比例", fontsize=9)
ax.set_title("13 个候选特征: 是否属于这个风格 (横轴) 与是否独立于现有风格 (纵轴, 虚线以下为独立)", fontsize=10.5, loc="left")
ax = axes[0, 1]
CC = ["#14181d", "#eb6834", "#2a78d6", "#7a838d", "#b9bec4"]
for (n, s), c in zip(NAVS.items(), CC):
    ax.plot(s.index, s, color=c, lw=2.0 if "合成: N0" in n else 1.5, label=n)
ax.axhline(1, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=8.5, frameon=False, loc="upper left")
ax.set_title("各版本指数相对中证全指全收益的净值 (2013-01 = 1)", fontsize=11, loc="left")
x = np.arange(len(EV)); lab = ["N0\n基准", "合成", "合成\n剔除市值", "N0\n剔除市值", "安慰剂\n市值最大"]
ax = axes[1, 0]
for i, (col, name, c, base_v) in enumerate((("截面解释力比: 加入后", "截面解释力比", "#eda100", ratio4), ("宽基: 加入后", "宽基", "#2a78d6", float(pd.Series(ts4["broad"]).median())),
                                           ("行业: 加入后", "行业", "#1baf7a", float(pd.Series(ts4["sw1"]).median())), ("中证500", "中证 500", "#eb6834", float(ts4["broad"]["000905.XSHG"])))):
    bars = ax.bar(x + (i - 1.5) * 0.2, EV[col] - base_v, width=0.19, color=c, edgecolor="white", label=name)
    for b__, v in zip(bars, EV[col] - base_v):
        ax.text(b__.get_x() + b__.get_width() / 2, v + 0.003, f"{v:+.3f}", ha="center", fontsize=7, rotation=90)
ax.axhline(0, color="#7a838d", lw=0.8); ax.set_xticks(x); ax.set_xticklabels(lab, fontsize=8.5); ax.grid(alpha=0.25, axis="y"); ax.set_ylim(top=float((EV["中证500"] - float(ts4["broad"]["000905.XSHG"])).max()) + 0.06)
ax.legend(fontsize=8.5, frameon=False, ncol=4, loc="upper left"); ax.set_title("作为第五个风格加入后, 解释力相对四风格的提高", fontsize=11, loc="left")
ax = axes[1, 1]
ax.bar(x - 0.2, EV["四风格解释比例"], width=0.38, color="#7a838d", edgecolor="white", label="四风格对它的解释比例 (低于 0.5 算独立)")
ax.bar(x + 0.2, EV["对出口: 市场领先一季"], width=0.38, color="#eb6834", edgecolor="white", label="超额领先出口同比一季的相关")
for i, (a1, a2) in enumerate(zip(EV["四风格解释比例"], EV["对出口: 市场领先一季"])):
    ax.text(i - 0.2, a1 + 0.01, f"{a1:.2f}", ha="center", fontsize=8.5); ax.text(i + 0.2, max(a2, 0) + 0.01, f"{a2:+.2f}", ha="center", fontsize=8.5)
ax.axhline(0.5, color="#14181d", lw=1, ls="--"); ax.set_xticks(x); ax.set_xticklabels(lab, fontsize=8.5); ax.grid(alpha=0.25, axis="y"); ax.set_ylim(0, 0.95); ax.legend(fontsize=8.5, frameon=False, loc="upper left")
ax.set_title("独立性与对出口的敏感度", fontsize=11, loc="left")
fig.suptitle("「国家制造」风格: 补充特征之后", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "national_features.png", dpi=130)
(OUT / "r7_summary.json").write_text(json.dumps({"features": FT.reset_index().to_dict("records"), "admitted": [FCN[k] for k in adm], "eval": EV.reset_index().to_dict("records"), "verdict": verdict,
                                                 "four_style_base": {"截面解释力比": ratio4, "宽基": float(pd.Series(ts4["broad"]).median()), "行业": float(pd.Series(ts4["sw1"]).median())}},
                                                ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 60); pd.set_option("display.max_colwidth", 60)
print("\n[逐个特征]\n", FT.drop(columns=["维度"]).round(2).to_string())
print("\n[合成与对照]\n", EV.round(3).T.to_string())
print("\n四风格基准:", {"截面解释力比": round(ratio4, 3), "宽基": round(float(pd.Series(ts4["broad"]).median()), 3), "行业": round(float(pd.Series(ts4["sw1"]).median()), 3)})
print("判定:", verdict)
print("DONE")
