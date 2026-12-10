"""r22 (SPEC.4.43 之三): 域内因子增强 —— 每个投资域里, 因子只在域内评估与选择, 多头侧限持 N 只 (30 / 50 / 100, 等权)。
每个域 × 五个风格: 域内风格增强 (风格范围里合成分最高的 N 只) 对 域内风格组合 (风格得分最高的 N 只);
每个域另有不分风格的域内因子组合 (合成分最高的 N 只) 对 域基准 (流通市值加权)。同时给出基金池的投资域分布。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r22_domain_enhance.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import r17_lib as RL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r22" / "results"
OUT.mkdir(parents=True, exist_ok=True)
DOM = {nm: DL.build_domain(nm, mk) for nm, mk in DL.DOMAINS.items()}
SN = [CN[s] for s in STY]
ann = lambda r: float((1 + r.dropna()).prod() ** (12 / max(len(r.dropna()), 1)) - 1) * 100  # noqa: E731

# ---------- 基金池的投资域
A = DL.a.load_frame("gild_cn_fund_archives_ootv_long").reset_index(drop=True)
A = A[(A["fundcode"] == A["maincode"]) & (A["investmenttype"] == 16) & A["fundtypecode"].isin([1101, 1103]) & ~A["investstyle"].isin([84, 118, 128, 139, 137, 93, 53, 54, 11, 49, 91, 97, 5, 39, 40])]
FD = pd.DataFrame([{"基金": r.fundcode, "简称": r.fundabbr, **DL.fund_domain(r.performancebenchmark, r.investfield), "业绩基准": r.performancebenchmark} for r in A.itertuples()])
FD.to_csv(OUT / "fund_domain.csv", index=False, encoding="utf-8")
dist = FD.groupby("域").agg(基金只数=("基金", "size"), 有港股成分的占比=("港股权重", lambda x: float((x > 0).mean() * 100))).sort_values("基金只数", ascending=False)
basis = FD["依据"].value_counts()

# ---------- 每个域 × 每个风格
rows, REL = [], {}
for nm, d in DOM.items():
    per_ok = d["enh_net"].notna().all(axis=1) & d["base_net"].notna().all(axis=1) & d["bench_net"].notna()
    icw = d["ic"].dropna()
    for s in SN:
        e, b, m = d["enh_net"].loc[per_ok, s], d["base_net"].loc[per_ok, s], d["bench_net"][per_ok]
        if len(e) < 24:
            continue
        mt, v = RL.rel_metrics(e, b)
        h1, h2 = e.index < RL.H2, e.index >= RL.H2
        x = np.log1p(e) - np.log1p(b)
        rows.append({"域": nm, "持有只数": d["N"], "域内月均只数": round(d["size_mean"]), "风格": s, "起始": str(e.index[0].date()), "月数": int(len(e)), "风格组合年化%": ann(b), "风格增强年化%": ann(e), "域基准年化%": ann(m),
                     "增强比风格组合每年多%": mt["年化相对%"], "相对最大回撤%": mt["相对最大回撤%"], "月度跑赢%": mt["月度跑赢%"], "信息比率": mt["信息比率"], "跑输的年份": mt["跑输的年份"],
                     "前段每年多%": float(x[h1].mean() * 1200) if h1.sum() > 6 else np.nan, "后段每年多%": float(x[h2].mean() * 1200) if h2.sum() > 6 else np.nan,
                     "增强相对域基准的年化超额%": RL.rel_metrics(e, m)[0]["年化相对%"], "月均换手%": d["turn"][f"风格增强_{s}"] * 100})
        REL[(nm, s)] = pd.Series(v.values, index=DL.C.exit[DL.T0:DL.TR][per_ok.values][-len(v):])
    al, m = d["alpha_net"][per_ok], d["bench_net"][per_ok]
    if len(al) >= 24:
        mt, v = RL.rel_metrics(al, m); x = np.log1p(al) - np.log1p(m)
        rows.append({"域": nm, "持有只数": d["N"], "域内月均只数": round(d["size_mean"]), "风格": "不分风格 (对域基准)", "起始": str(al.index[0].date()), "月数": int(len(al)), "风格组合年化%": np.nan, "风格增强年化%": ann(al), "域基准年化%": ann(m),
                     "增强比风格组合每年多%": mt["年化相对%"], "相对最大回撤%": mt["相对最大回撤%"], "月度跑赢%": mt["月度跑赢%"], "信息比率": mt["信息比率"], "跑输的年份": mt["跑输的年份"],
                     "前段每年多%": float(x[x.index < RL.H2].mean() * 1200) if (x.index < RL.H2).sum() > 6 else np.nan, "后段每年多%": float(x[x.index >= RL.H2].mean() * 1200),
                     "增强相对域基准的年化超额%": mt["年化相对%"], "月均换手%": d["turn"]["因子组合"] * 100})
        REL[(nm, "不分风格")] = pd.Series(v.values, index=DL.C.exit[DL.T0:DL.TR][per_ok.values][-len(v):])
TAB = pd.DataFrame(rows)
ICT = pd.DataFrame([{"域": nm, "持有只数": d["N"], "域内月均只数": round(d["size_mean"]), "合成分域内秩相关均值": float(d["ic"].mean()), "秩相关月胜率%": float((d["ic"].dropna() > 0).mean() * 100),
                     "秩相关信息比率": float(d["ic"].mean() / d["ic"].std() * np.sqrt(12)), "回退全市场评估的月份占比%": d["fallback_share"] * 100, "增强起始": d["first_enh"]} for nm, d in DOM.items()])
TAB.round(3).to_csv(OUT / "domain_enhance.csv", index=False, encoding="utf-8"); ICT.round(4).to_csv(OUT / "domain_ic.csv", index=False, encoding="utf-8")
sty_rows = TAB[TAB["风格"].isin(SN)]
bydom = sty_rows.groupby("域", sort=False).agg(持有只数=("持有只数", "first"), 五风格平均每年多=("增强比风格组合每年多%", "mean"), 为正的风格数=("增强比风格组合每年多%", lambda x: int((x > 0).sum())),
                                              最深的相对回撤=("相对最大回撤%", "min"), 回撤在10以内的风格数=("相对最大回撤%", lambda x: int((x >= -10).sum())), 平均月度跑赢=("月度跑赢%", "mean"), 平均信息比率=("信息比率", "mean"))
alpha_rows = TAB[TAB["风格"] == "不分风格 (对域基准)"].set_index("域")
summ = {"n_pool": int(len(FD)), "domain_dist": json.loads(dist.reset_index().round(1).to_json(orient="records", force_ascii=False)), "basis": basis.to_dict(),
        "n_cells": int(len(sty_rows)), "n_positive": int((sty_rows["增强比风格组合每年多%"] > 0).sum()), "n_both_halves_positive": int(((sty_rows["前段每年多%"] > 0) & (sty_rows["后段每年多%"] > 0)).sum()),
        "n_dd_within_10": int((sty_rows["相对最大回撤%"] >= -10).sum()), "median_excess": float(sty_rows["增强比风格组合每年多%"].median()), "median_dd": float(sty_rows["相对最大回撤%"].median()),
        "by_domain": json.loads(bydom.reset_index().round(2).to_json(orient="records", force_ascii=False)), "ic": json.loads(ICT.round(3).to_json(orient="records", force_ascii=False)),
        "alpha_vs_bench": json.loads(alpha_rows[["持有只数", "风格增强年化%", "域基准年化%", "增强比风格组合每年多%", "相对最大回撤%", "月度跑赢%", "信息比率"]].reset_index().round(2).to_json(orient="records", force_ascii=False))}
(OUT / "r22_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
BROAD = ["沪深300", "中证500", "中证800", "中证1000", "中证2000", "全市场"]
fig, axes = plt.subplots(2, 3, figsize=(23, 12.5))
for ax, nm in zip(axes.ravel(), BROAD):
    for s, st in zip(SN, STY):
        if (nm, s) in REL:
            v = REL[(nm, s)]; r = TAB[(TAB["域"] == nm) & (TAB["风格"] == s)].iloc[0]
            ax.plot(v.index, v, color=PL.COL[st], lw=2.0, label=f"{s}: 每年 {r['增强比风格组合每年多%']:+.1f}%, 回撤 {r['相对最大回撤%']:.0f}%")
    if (nm, "不分风格") in REL:
        v = REL[(nm, "不分风格")]; r = alpha_rows.loc[nm]
        ax.plot(v.index, v, color="#14181d", lw=2.4, ls="--", label=f"不分风格的因子组合 ÷ 域基准: 每年 {r['增强比风格组合每年多%']:+.1f}%, 回撤 {r['相对最大回撤%']:.0f}%")
    ax.axhline(1, color="#14181d", lw=0.8); ax.set_yscale("log"); ax.grid(alpha=0.25, which="both"); ax.legend(fontsize=9.3, frameon=False, loc="upper left")
    ax.set_title(f"{nm} (域内约 {DOM[nm]['size_mean']:.0f} 只, 持有 {DOM[nm]['N']} 只): 域内风格增强 ÷ 域内风格组合", loc="left", fontsize=12.5)
fig.suptitle("域内因子增强 (因子只在域内评估与选择; 多头侧限持 N 只, 等权; 扣费后; 对数坐标)", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "domain_enhance_broad.png", dpi=105)

fig, axes = plt.subplots(1, 2, figsize=(23, 9), gridspec_kw={"width_ratios": [1.5, 1]})
ax = axes[0]
order = list(DOM); P = sty_rows.pivot(index="域", columns="风格", values="增强比风格组合每年多%").reindex(order)[SN]
y = np.arange(len(order)); h = 0.16
for j, (s, st) in enumerate(zip(SN, STY)):
    ax.barh(y + (j - 2) * h, P[s].values, h, color=PL.COL[st], label=s)
ax.set_yticks(y); ax.set_yticklabels([f"{nm} ({DOM[nm]['N']} 只)" for nm in order], fontsize=11); ax.invert_yaxis(); ax.axvline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25, axis="x")
ax.legend(ncol=5, fontsize=10, frameon=False, loc="lower right"); ax.set_xlabel("域内风格增强比域内风格组合每年多 (%)"); ax.set_title("18 个域 × 5 个风格: 增强比风格组合每年多多少", loc="left", fontsize=12.5)
ax = axes[1]
av = alpha_rows.reindex(order)
ax.barh(y, av["增强比风格组合每年多%"].values, 0.6, color="#14181d")
for i, nm in enumerate(order):
    if nm in alpha_rows.index:
        ax.text(max(av.loc[nm, "增强比风格组合每年多%"], 0) + 0.3, i, f"回撤 {av.loc[nm, '相对最大回撤%']:.0f}%, 月度跑赢 {av.loc[nm, '月度跑赢%']:.0f}%", va="center", fontsize=9.5, color="#3a4048")
ax.set_yticks(y); ax.set_yticklabels([""] * len(order)); ax.invert_yaxis(); ax.axvline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25, axis="x"); ax.set_xlabel("域内因子组合比域基准每年多 (%)")
ax.set_title("不分风格: 域内合成分最高的 N 只 对 域基准", loc="left", fontsize=12.5)
fig.suptitle("各投资域内的因子增强效果 (扣费后)", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "domain_enhance_all.png", dpi=105)
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
print(dist.round(1).to_string()); print(basis.to_string())
print(ICT.round(3).to_string(index=False)); print(bydom.round(2).to_string())
print(alpha_rows[["持有只数", "风格增强年化%", "域基准年化%", "增强比风格组合每年多%", "相对最大回撤%", "月度跑赢%", "信息比率", "前段每年多%", "后段每年多%", "月均换手%"]].round(2).to_string())
print(sty_rows[sty_rows["域"].isin(BROAD)][["域", "风格", "风格组合年化%", "风格增强年化%", "域基准年化%", "增强比风格组合每年多%", "相对最大回撤%", "月度跑赢%", "信息比率", "前段每年多%", "后段每年多%", "月均换手%"]].round(2).to_string(index=False))
print(json.dumps({k: summ[k] for k in ("n_cells", "n_positive", "n_both_halves_positive", "n_dd_within_10", "median_excess", "median_dd")}, ensure_ascii=False))
print("DONE")
