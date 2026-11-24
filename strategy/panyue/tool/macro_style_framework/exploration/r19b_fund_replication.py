"""r19b (SPEC.4.34a + 4.37 之二): 基金复现 —— 用风格增强来复现, 看最优秀的一批基金里有多少能跑赢量化模型。
三组基金 (截至 2026-07-31): 近 10 年年化 ≥ 8%、近 5 年年化 ≥ 10%、近 3 年年化 ≥ 20%; 各自独立评价。
每月末用基金此前 52 周的净值周收益, 对五条风格指数、中证全指、现金做约束回归 (权重非负、合计为 1), 下一个持有期按权重持有:
  对照 (只持有风格指数) / 标准模型 (各风格 5% 档增强 + 分层的残差增强多头) / 加强模型 (各风格 10% 档增强 + 不分层的残差增强多头)。
另出南方君信的收益法风格权重时序。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r19b_fund_replication.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fund_lib as FL  # noqa: E402
from fund_lib import (A, ASSETS, BIG, C, END, FP, FUND, G, GWK, MINW, PL, POS, SL, SLEEVE_CFG, STY, T0, TR, TS, VERS, WIN, Xall, a, ann, bench, ent, ext, gf_all, n_pool, names, sig, span,  # noqa: E402,F401
                      style_weights, wk, wkx)

OUT = PL.ROUNDS / "r19" / "results"
OUT.mkdir(parents=True, exist_ok=True)
GROUPS = {"近 10 年年化 ≥ 8%": (pd.Timestamp("2016-07-29"), 10, 0.08), "近 5 年年化 ≥ 10%": (pd.Timestamp("2021-07-30"), 5, 0.10), "近 3 年年化 ≥ 20%": (pd.Timestamp("2023-07-31"), 3, 0.20)}


def replicate(f, w0, keep=False):
    ks = [k for k in range(T0, TR) if sig[k] >= w0]
    yv = GWK[f].values; wt, r2s = [], []
    for k in ks:
        w, r2 = style_weights(yv[max(0, POS[k] - WIN):POS[k]], Xall[max(0, POS[k] - WIN):POS[k]])
        wt.append(w if w is not None else np.full(len(ASSETS), np.nan)); r2s.append(r2)
    Wf = pd.DataFrame(wt, index=sig[ks], columns=ASSETS); idx = Wf.index[Wf.notna().all(axis=1)]
    if len(idx) < 24:
        return None
    rf = FP.loc[idx, f]; rec = {"基金": f, "月数": int(len(idx)), "基金年化%": ann(rf), "回归解释比例(均)": float(np.nanmean(r2s)), **{f"权重_{c}": float(Wf.loc[idx, c].mean()) for c in ASSETS}}
    ser = {"基金": rf}
    for v in VERS:
        rv = (Wf.loc[idx] * SL[v].loc[idx]).sum(axis=1); ser[v] = rv
        rec[f"{v}年化%"] = ann(rv); rec[f"{v}相关"] = float(rf.corr(rv)); rec[f"跑赢{v}"] = bool(rec["基金年化%"] > rec[f"{v}年化%"])
    return rec, (pd.DataFrame(ser) if keep else None), (Wf.loc[idx] if keep else None)


def cum(lo, hi):
    return (1 + G.loc[(G.index > lo) & (G.index <= hi)].fillna(0)).prod() - 1


RT, AGG, AVGW, GS, ALLREF = [], {}, {}, {}, {}
for gn, (w0, yrs, thr) in GROUPS.items():
    alive = span.index[(span["min"] <= w0) & (span["max"] >= END)]
    ar = ((1 + cum(w0, END)) ** (1 / yrs) - 1).reindex(alive).dropna()
    pick = list(ar.index[ar >= thr])
    sers, wts = {}, {}
    for f in pick:
        out = replicate(f, w0, keep=True)
        if out is None:
            continue
        rec, ser, Wf = out
        RT.append({"组": gn, "风格分类": names.get(f), **rec}); sers[f] = ser; wts[f] = Wf
    g = pd.DataFrame([r for r in RT if r["组"] == gn])
    AGG[gn] = pd.concat(sers, axis=1).T.groupby(level=1).mean().T; AVGW[gn] = pd.concat(wts, axis=1).T.groupby(level=1).mean().T[ASSETS]
    ref = pd.DataFrame([o[0] for o in (replicate(f, w0) for f in alive if f in ar.index) if o is not None])        # 对照: 同一窗口全部存续基金
    GS[gn] = {"存续基金只数": int(len(ar)), "达标只数": int(len(pick)), "达标占比%": float(len(pick) / len(ar) * 100), "完成复现的只数": int(len(g)), "基金年化中位%": float(g["基金年化%"].median()),
              **{f"{v}年化中位%": float(g[f"{v}年化%"].median()) for v in VERS}, **{f"跑赢{v}的占比%": float(g[f"跑赢{v}"].mean() * 100) for v in VERS}, **{f"跑赢{v}的只数": int(g[f"跑赢{v}"].sum()) for v in VERS},
              **{f"{v}相关中位": float(g[f"{v}相关"].median()) for v in VERS}, "形似占比%(加强模型)": float((g["加强模型相关"] >= 0.85).mean() * 100), "形似占比%(标准模型)": float((g["标准模型相关"] >= 0.85).mean() * 100),
              "平均权重%": {c: float(g[f"权重_{c}"].mean() * 100) for c in ASSETS}}
    ALLREF[gn] = {"只数": int(len(ref)), "基金年化中位%": float(ref["基金年化%"].median()), **{f"{v}年化中位%": float(ref[f"{v}年化%"].median()) for v in VERS}, **{f"跑赢{v}的占比%": float(ref[f"跑赢{v}"].mean() * 100) for v in VERS}}
    print(gn, json.dumps(GS[gn], ensure_ascii=False), "\n   全部存续基金:", json.dumps(ALLREF[gn], ensure_ascii=False), flush=True)
    AGG[gn].round(6).to_csv(OUT / f"fund_replication_agg_{yrs}y.csv", encoding="utf-8")
RT = pd.DataFrame(RT); RT.round(4).to_csv(OUT / "fund_replication.csv", index=False, encoding="utf-8")

# ---------- 4. 南方君信: 收益法权重全程 (自成立满 40 周起)
gfw = (1 + gf_all.fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1
wk_all = wk.loc[wk.index.intersection(gfw.index)]; gfw = gfw.loc[wk_all.index]
fw, fr = [], []
for k in range(T0, TS):
    pos = int(np.searchsorted(wk_all.index, sig[k], side="right"))
    w, r2 = style_weights(gfw.values[max(0, pos - WIN):pos], wk_all[ASSETS].values[max(0, pos - WIN):pos])
    if w is not None:
        fw.append(pd.Series(w, index=ASSETS, name=sig[k])); fr.append(r2)
FW = pd.DataFrame(fw); FW["回归解释比例"] = fr
FW.round(4).to_csv(OUT / "fund_005741_style_weights_returns.csv", encoding="utf-8")
kk = [k for k in range(T0, TR) if sig[k] in FW.index]
FS = pd.DataFrame({"基金": pd.Series({sig[k]: float((1 + gf_all.loc[(gf_all.index > ent[k]) & (gf_all.index <= ext[k])].fillna(0)).prod() - 1) for k in kk})})
for v in VERS:
    FS[v] = (FW.loc[FS.index, ASSETS] * SL[v].loc[FS.index]).sum(axis=1)
FS.round(6).to_csv(OUT / "fund_005741_replication.csv", encoding="utf-8")
fsum = {"月数": int(len(FS)), "起": str(FS.index[0].date()), "基金年化%": ann(FS["基金"]), **{f"{v}年化%": ann(FS[v]) for v in VERS}, **{f"{v}相关": float(FS["基金"].corr(FS[v])) for v in VERS},
        "回归解释比例(均)": float(np.nanmean(fr)), "最新权重": FW[ASSETS].iloc[-1].round(3).to_dict(), "最新权重日期": str(FW.index[-1].date())}
w10 = GROUPS["近 10 年年化 ≥ 8%"][0]
summ = {"n_pool": n_pool, "groups": GS, "all_funds_reference": ALLREF, "sleeve_configs": SLEEVE_CFG, "fund_005741": fsum,
        "sleeves_ann_since_2016_08": {v: {c: ann(SL[v].loc[SL[v].index >= w10, c]) for c in ASSETS[:6]} for v in VERS}}
(OUT / "r19b_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

# ---------- 5. 图
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
ACOL = [PL.COL[s] for s in STY] + ["#6b7280", "#d9dce0"]
LC = {"基金": "#14181d", "只持有风格指数": "#9aa1a9", "标准模型": "#2a78d6", "加强模型": "#eb6834"}
xdate = lambda idx: ext[[list(sig).index(d) for d in idx]]  # noqa: E731
fig, axes = plt.subplots(3, 3, figsize=(24, 19))
for j, gn in enumerate(GROUPS):
    g = RT[RT["组"] == gn]; s_ = GS[gn]
    ax = axes[0, j]; nav = (1 + AGG[gn]).cumprod()
    for c, lab in (("基金", f"达标基金等权 ({len(g)} 只)"), ("只持有风格指数", "对照: 按它们的风格权重只持有风格指数"), ("标准模型", "量化模型 · 标准"), ("加强模型", "量化模型 · 加强")):
        ax.plot(xdate(nav.index), nav[c], color=LC[c], lw=2.5 if c != "只持有风格指数" else 1.6, label=f"{lab}  年化 {ann(AGG[gn][c]):+.1f}%")
    ax.set_yscale("log"); ax.grid(alpha=0.25, which="both"); ax.legend(fontsize=9.6, frameon=False, loc="upper left")
    ax.set_title(f"{gn}: 基金等权 对 各自模型的等权 (对数坐标)", loc="left", fontsize=12.5)
    ax = axes[1, j]
    lo, hi = min(g["基金年化%"].min(), g["加强模型年化%"].min(), g["标准模型年化%"].min()) - 2, max(g["基金年化%"].max(), g["加强模型年化%"].max()) + 2
    ax.scatter(g["标准模型年化%"], g["基金年化%"], s=15, color=LC["标准模型"], alpha=0.55, label=f"对标准模型: 跑赢 {s_['跑赢标准模型的只数']} 只 ({s_['跑赢标准模型的占比%']:.0f}%)")
    ax.scatter(g["加强模型年化%"], g["基金年化%"], s=15, color=LC["加强模型"], alpha=0.55, label=f"对加强模型: 跑赢 {s_['跑赢加强模型的只数']} 只 ({s_['跑赢加强模型的占比%']:.0f}%)")
    ax.plot([lo, hi], [lo, hi], color="#14181d", lw=1, ls="--"); ax.set_xlim(lo, hi); ax.set_ylim(lo, hi); ax.grid(alpha=0.25); ax.legend(fontsize=10, frameon=False, loc="lower right")
    ax.set_xlabel("按该基金风格权重配出来的模型年化 (%)"); ax.set_ylabel("基金实际年化 (%)"); ax.set_title(f"{gn}: 逐只比较 (虚线以上 = 基金跑赢模型)", loc="left", fontsize=12.5)
    ax = axes[2, j]
    ax.stackplot(AVGW[gn].index, [AVGW[gn][c].values for c in ASSETS], labels=ASSETS, colors=ACOL, alpha=0.92); ax.set_ylim(0, 1); ax.grid(alpha=0.25)
    ax.legend(ncol=4, fontsize=9, frameon=False, loc="lower left"); ax.set_title(f"{gn}: 这批基金平均的风格权重", loc="left", fontsize=12.5)
fig.suptitle(f"最优秀的一批基金 对 量化模型 (按每只基金自己的风格权重, 持有风格增强与残差增强; 只用当时已知的数据; 至 {ext[TR - 1].date()})", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(OUT / "fund_replication.png", dpi=100)

fig, axes = plt.subplots(1, 2, figsize=(21, 6.6))
ax = axes[0]
ax.stackplot(FW.index, [FW[c].values for c in ASSETS], labels=ASSETS, colors=ACOL, alpha=0.92); ax.set_ylim(0, 1); ax.grid(alpha=0.25); ax.legend(ncol=4, fontsize=10, frameon=False, loc="lower left")
ax.set_title("南方君信混合 (005741): 收益法的风格权重 (净值周收益对 7 个资产的 52 周滚动回归, 权重非负、合计为 1)", loc="left", fontsize=12)
ax = axes[1]; nav = (1 + FS).cumprod()
for c, lab in (("基金", "基金实际"), ("只持有风格指数", "对照: 只持有风格指数"), ("标准模型", "量化模型 · 标准"), ("加强模型", "量化模型 · 加强")):
    ax.plot(xdate(nav.index), nav[c], color=LC[c], lw=2.4 if c != "只持有风格指数" else 1.6, label=f"{lab}  年化 {ann(FS[c]):+.1f}%")
ax.grid(alpha=0.25); ax.legend(fontsize=10.5, frameon=False, loc="upper left"); ax.set_title(f"南方君信: 实际净值 对 模型净值 (月度相关 标准 {fsum['标准模型相关']:.2f} / 加强 {fsum['加强模型相关']:.2f})", loc="left", fontsize=12)
fig.tight_layout(); fig.savefig(OUT / "fund_005741_replication.png", dpi=105)
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
print(json.dumps({"sleeve_configs": SLEEVE_CFG, "fund_005741": fsum, "sleeves": summ["sleeves_ann_since_2016_08"]}, ensure_ascii=False, indent=1, default=float))
for gn in GROUPS:
    g = RT[RT["组"] == gn]
    print("\n==", gn, "跑赢加强模型的基金 (年化最高的 12 只)")
    print(g[g["跑赢加强模型"]].sort_values("基金年化%", ascending=False).head(12)[["基金", "风格分类", "月数", "基金年化%", "标准模型年化%", "加强模型年化%", "加强模型相关", "权重_成长", "权重_高波低流", "权重_低波红利", "权重_现金"]].round(2).to_string(index=False))
print("DONE")
