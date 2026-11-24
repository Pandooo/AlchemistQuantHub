"""r24 (SPEC.4.45): 每个域、每个风格各自选因子合成增强风格 —— 三种选因子口径并列 (全 A 选 / 域内选 / 域内分风格选)。
回答两件事: 不同域里同样的规则是否挑出不同的因子集; 分得更细之后增强效果是否更好。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r24_domain_style_selection.py"""
from __future__ import annotations

import json
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import r17_lib as RL  # noqa: E402
from r17_lib import CN, EL, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r24" / "results"
OUT.mkdir(parents=True, exist_ok=True)
D2 = {nm: DL.build_domain_styles(nm, mk) for nm, mk in DL.DOMAINS.items()}
SN = [CN[s] for s in STY]; V = list(DL.VARIANTS)
CODES = pd.read_parquet(EL.CACHE / "meta.parquet").sort_index()["code"].values

# ---------- 效果: 每个域 × 风格 × 口径
rows = []
for nm, d in D2.items():
    for s in SN:
        ok = d["base_net"][s].notna()
        for v in V:
            ok &= d["enh_net"][v][s].notna()
        if ok.sum() < 24:
            continue
        b = d["base_net"].loc[ok, s]
        for v in V:
            e = d["enh_net"][v].loc[ok, s]; m, _ = RL.rel_metrics(e, b); x = np.log1p(e) - np.log1p(b); icv = d["ic"][v][s].dropna()
            rows.append({"域": nm, "持有只数": d["N"], "风格": s, "口径": v, "月数": int(ok.sum()), "每年多%": m["年化相对%"], "信息比率": m["信息比率"], "相对最大回撤%": m["相对最大回撤%"], "月度跑赢%": m["月度跑赢%"],
                         "前段每年多%": float(x[x.index < RL.H2].mean() * 1200) if (x.index < RL.H2).sum() > 6 else np.nan, "后段每年多%": float(x[x.index >= RL.H2].mean() * 1200),
                         "范围内秩相关均值": float(icv.mean()), "范围内秩相关月胜率%": float((icv > 0).mean() * 100)})
TAB = pd.DataFrame(rows); TAB.round(3).to_csv(OUT / "selection_compare.csv", index=False, encoding="utf-8")
W = {c: TAB.pivot_table(index=["域", "风格"], columns="口径", values=c, sort=False)[V] for c in ("每年多%", "信息比率", "相对最大回撤%", "前段每年多%", "后段每年多%", "范围内秩相关均值", "范围内秩相关月胜率%")}


def judge(hi, lo):
    r = {}
    for tag, key in (("全样本", "每年多%"), ("前段", "前段每年多%"), ("后段", "后段每年多%")):
        dlt = (W[key][hi] - W[key][lo]).dropna()
        r[tag] = {"更高的组合占比%": float((dlt > 0).mean() * 100), "差的中位数": float(dlt.median()), "差的均值": float(dlt.mean()), "组合数": int(len(dlt))}
    r["成立"] = bool(all(r[t]["更高的组合占比%"] > 60 and r[t]["差的中位数"] > 0 for t in ("全样本", "前段", "后段")))
    dic = (W["范围内秩相关均值"][hi] - W["范围内秩相关均值"][lo]).dropna()
    r["范围内秩相关更高的组合占比%"] = float((dic > 0).mean() * 100); r["信息比率更高的组合占比%"] = float(((W["信息比率"][hi] - W["信息比率"][lo]) > 0).mean() * 100)
    return r


JUDGE = {"丙 (域内分风格选) 对 乙 (域内选)": judge("域内分风格选", "域内选"), "乙 (域内选) 对 甲 (全A选)": judge("域内选", "全A选"), "丙 (域内分风格选) 对 甲 (全A选)": judge("域内分风格选", "全A选")}
bydom = TAB.groupby(["域", "口径"], sort=False).agg(每年多=("每年多%", "mean"), 信息比率=("信息比率", "mean"), 相对最大回撤=("相对最大回撤%", "mean"), 秩相关月胜率=("范围内秩相关月胜率%", "mean")).unstack("口径")
bysty = TAB.groupby(["风格", "口径"], sort=False)[["每年多%", "信息比率"]].mean().unstack("口径")
med = TAB.groupby("口径", sort=False)[["每年多%", "信息比率", "相对最大回撤%", "月度跑赢%", "范围内秩相关均值", "范围内秩相关月胜率%"]].median().reindex(V)

# ---------- 因子集是否不同
OV = pd.concat([d["overlap"].assign(域=nm) for nm, d in D2.items() if len(d["overlap"])])
ov_dom = OV.groupby("域", sort=False)[["丙与甲", "丙与乙", "乙与甲"]].mean()
ov_sty = OV.groupby("风格", sort=False)[["丙与甲", "丙与乙", "乙与甲"]].mean().reindex(SN)
names = list(D2); X = pd.DataFrame(np.nan, index=names, columns=names)
for a_, b_ in combinations(names, 2):
    ts = sorted(set(D2[a_]["sets"]) & set(D2[b_]["sets"]))
    if ts:
        X.loc[a_, b_] = X.loc[b_, a_] = float(np.mean([len(np.intersect1d(D2[a_]["sets"][t]["域内选"], D2[b_]["sets"][t]["域内选"])) for t in ts]))
for a_ in names:
    X.loc[a_, a_] = 40.0
X.round(1).to_csv(OUT / "cross_domain_overlap.csv", encoding="utf-8")
topf = {}
for nm, d in D2.items():
    cnt = pd.Series(np.concatenate([st["域内选"] for st in d["sets"].values()])).value_counts(); tot = len(d["sets"])
    topf[nm] = [f"{CODES[i]} ({c / tot * 100:.0f}%)" for i, c in cnt.head(8).items()]
# 同一个域里, 五个风格各自的因子集之间的重合
sty_pair = {}
for nm, d in D2.items():
    v_ = []
    for st in d["sets"].values():
        ks = [s for s in STY if s in st]
        v_ += [len(np.intersect1d(st[a_], st[b_])) for a_, b_ in combinations(ks, 2)]
    sty_pair[nm] = float(np.mean(v_)) if v_ else np.nan
# 不分风格的域内因子组合: 全 A 选 对 域内选
al = []
for nm, d in D2.items():
    ok = d["alpha_net"]["全A选"].notna() & d["alpha_net"]["域内选"].notna() & d["bench_net"].notna()
    if ok.sum() >= 24:
        r = {"域": nm}
        for v in ("全A选", "域内选"):
            m, _ = RL.rel_metrics(d["alpha_net"][v][ok], d["bench_net"][ok]); r |= {f"{v}: 比域基准每年多%": m["年化相对%"], f"{v}: 信息比率": m["信息比率"]}
        al.append(r)
AL = pd.DataFrame(al)
summ = {"judge": JUDGE, "median_by_variant": json.loads(med.round(3).reset_index().to_json(orient="records", force_ascii=False)), "overlap_mean": OV[["丙与甲", "丙与乙", "乙与甲"]].mean().round(1).to_dict(),
        "overlap_by_domain": json.loads(ov_dom.round(1).reset_index().to_json(orient="records", force_ascii=False)), "overlap_by_style": json.loads(ov_sty.round(1).reset_index().to_json(orient="records", force_ascii=False)),
        "style_pair_overlap_within_domain": {k: round(v, 1) for k, v in sty_pair.items()}, "top_factors": topf, "fallback": {nm: d["fallback"] for nm, d in D2.items()},
        "alpha": json.loads(AL.round(2).to_json(orient="records", force_ascii=False)), "alpha_domain_better_share%": float((AL["域内选: 比域基准每年多%"] > AL["全A选: 比域基准每年多%"]).mean() * 100)}
(OUT / "r24_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
VC = {"全A选": "#9aa1a9", "域内选": "#2a78d6", "域内分风格选": "#eb6834"}
fig, axes = plt.subplots(2, 2, figsize=(22, 15))
ax = axes[0, 0]
P = bydom["每年多"].reindex(names); y = np.arange(len(names)); h = 0.26
for j, v in enumerate(V):
    ax.barh(y + (j - 1) * h, P[v].values, h, color=VC[v], label=v)
ax.set_yticks(y); ax.set_yticklabels([f"{nm} ({D2[nm]['N']} 只)" for nm in names], fontsize=10.5); ax.invert_yaxis(); ax.grid(alpha=0.25, axis="x"); ax.legend(fontsize=10.5, frameon=False, loc="lower right")
ax.set_xlabel("域内风格增强比域内风格组合每年多 (%, 五个风格平均)"); ax.set_title("三种选因子口径的增强效果 (按域)", loc="left", fontsize=12.5)
ax = axes[0, 1]
for (hi, lo, col, lab) in (("域内分风格选", "域内选", "#eb6834", "域内分风格选 对 域内选"), ("域内选", "全A选", "#2a78d6", "域内选 对 全A选")):
    dlt = (W["每年多%"][hi] - W["每年多%"][lo]).dropna()
    ax.hist(dlt.clip(-10, 10), bins=np.linspace(-10, 10, 41), color=col, alpha=0.6, label=f"{lab}: 中位 {dlt.median():+.2f}, {(dlt > 0).mean() * 100:.0f}% 的组合更高")
ax.axvline(0, color="#14181d", lw=1); ax.grid(alpha=0.25); ax.legend(fontsize=10.5, frameon=False, loc="upper left"); ax.set_xlabel("两种口径「每年多」之差 (百分点; 90 个 域 × 风格 组合)"); ax.set_ylabel("组合个数")
ax.set_title("分得更细之后是否更好: 逐个组合的差", loc="left", fontsize=12.5)
ax = axes[1, 0]
im = ax.imshow(X.values.astype(float), cmap="Blues", vmin=0, vmax=40)
ax.set_xticks(range(len(names))); ax.set_xticklabels(names, rotation=60, ha="right", fontsize=9.5); ax.set_yticks(range(len(names))); ax.set_yticklabels(names, fontsize=9.5)
for i in range(len(names)):
    for j in range(len(names)):
        if i != j and not np.isnan(X.values[i, j]):
            ax.text(j, i, f"{X.values[i, j]:.0f}", ha="center", va="center", fontsize=8, color="#14181d" if X.values[i, j] < 24 else "white")
fig.colorbar(im, ax=ax, fraction=0.04); ax.set_title("不同域各自选出的 40 个因子, 两两重合的个数 (各月平均)", loc="left", fontsize=12.5)
ax = axes[1, 1]
Q = ov_dom.reindex(names); h = 0.26
for j, (c, col, lab) in enumerate((("乙与甲", "#2a78d6", "域内选 与 全A选"), ("丙与乙", "#eb6834", "域内分风格选 与 域内选"), ("丙与甲", "#9aa1a9", "域内分风格选 与 全A选"))):
    ax.barh(y + (j - 1) * h, Q[c].values, h, color=col, label=lab)
ax.set_yticks(y); ax.set_yticklabels(names, fontsize=10.5); ax.invert_yaxis(); ax.set_xlim(0, 40); ax.grid(alpha=0.25, axis="x"); ax.legend(fontsize=10.5, frameon=False, loc="lower right")
ax.set_xlabel("40 个入选因子里重合的个数 (各月、各风格平均)"); ax.set_title("同一个域里, 三种口径选出的因子集有多像", loc="left", fontsize=12.5)
fig.suptitle("每个域、每个风格各自选因子: 因子集是否不同, 效果是否更好 (2015-02 至 2026-07)", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "domain_style_selection.png", dpi=105)
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
print(json.dumps(JUDGE, ensure_ascii=False, indent=1)); print(med.round(3).to_string())
print(bydom.round(2).to_string()); print(bysty.round(2).to_string())
print("重合 (总体均值):", summ["overlap_mean"]); print(ov_dom.round(1).to_string()); print(ov_sty.round(1).to_string())
print("同一域内五个风格各自的因子集两两重合:", summ["style_pair_overlap_within_domain"])
print(X.loc[["沪深300", "中证500", "中证1000", "中证2000", "全市场", "科技", "医药", "消费"], ["沪深300", "中证500", "中证1000", "中证2000", "全市场", "科技", "医药", "消费"]].round(0).to_string())
print(AL.round(2).to_string(index=False))
for k in ("沪深300", "中证1000", "全市场", "科技"):
    print(k, topf[k])
print("DONE")
