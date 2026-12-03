"""r17c (SPEC.4.32 之四): 用层一定下来的合成分, 给每个风格做三档增强 (相对风格指数的回撤 2 / 5 / 10 以内)。
成分内: 风格指数成分里按行业 × 市值三档分层, 合成分去掉行业、市值、风格, 每层保留 5/6、2/3、1/2、1/3, 换手缓冲 0.25。
范围内: 风格范围 (得分最高 30%) 里取合成分最高的三分之一 (只数同风格指数), 再与风格指数按 25 / 50 / 75 / 100% 混合。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 .../r17c_three_tiers.py ["方案名" ...]   (不给方案名则读 r17b 的取舍结果)"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r17_lib as RL  # noqa: E402
import r17_sel as SEL  # noqa: E402
from r17_lib import CN, EL, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r17" / "results"
C = PL.Ctx(); FA = EL.Factors()
TS, TR = RL.cut_index(C.sig)
T0, sig, n, T = RL.T0, C.sig, C.n, C.T
fm = np.load(OUT / "factor_monthly.npz"); LAB = np.load(OUT / "rolling_labels.npz"); ICS = dict(np.load(OUT / "scope_ic.npz"))
SEL.init(fm["IC"], fm["TOP"], fm["BOT"], LAB, ICS, STY, FA.model, FA.R, C.U)
S17 = json.loads((OUT / "r17b_summary.json").read_text(encoding="utf-8"))
NAMES = [a for a in sys.argv[1:] if not a.startswith("--")] or [S17["pick"]]
BUF, CAPS = 0.25, (2.0, 5.0, 10.0)
ind = np.nan_to_num(C.P["ind"].values, nan=-1).astype(int)
SZ = np.stack([np.nan_to_num(C.S5[s].values.astype(float)) for s in STY], axis=2)
MV, U = C.MV, C.U
IPK = {s: C.E.picks(C.S5[s]) for s in STY}
SPK = {s: C.E.picks(C.S5[s], pct=0.30) for s in STY}
DM = pd.read_parquet(OUT / "scheme_monthly.parquet")


def composite(f, w, t, idx):
    R = FA.R[f, t][:, idx].astype(np.float32); ok = ~np.isnan(R)
    return (np.where(ok, R - 0.5, 0.0) * w[:, None]).sum(axis=0) / np.abs(w).sum()


def neutral(sc, t, idx):
    X = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), SZ[t, idx]] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])
    return sc - X @ (np.linalg.pinv(X) @ sc)


def run_cut(W):
    W = W.copy(); W[TR:] = 0                                                     # 7 月末截面不计收益
    return C.run(W, T0).iloc[:TR - T0]


def half(net, bnet, lo, hi):
    m = (net.index >= lo) & (net.index < hi)
    return RL.rel_metrics(net[m], bnet[m])[0]


def strat_keep(items, buf=BUF):
    """分层保留: items[t] = (股票序号, 层内分配用的权重 b, 层号 g, 合成分 sc, 每行所在层的保留只数 k, 每行所在层的目标权重 gw)。
    每层里已持有且名次仍在 k × (1 + 缓冲) 以内的继续持有, 其余按名次补足 k 只; 层内权重按 b 的比例, 层权重 = gw。"""
    W = np.zeros((T, n), dtype=np.float32); held = np.zeros(n, dtype=bool)
    for t, (idx, b, g, sc, k, gw) in items.items():
        d = pd.DataFrame({"g": g, "s": sc, "b": b, "h": held[idx], "k": k, "gw": gw})
        d["rk"] = d.groupby("g")["s"].rank(ascending=False, method="first")
        stay = d["h"] & (d["rk"] <= d["k"] * (1 + buf))
        d["rk2"] = pd.Series(np.where(stay, -1.0, d["rk"])).groupby(d["g"]).rank(method="first")
        kept = (d["rk2"] <= d["k"]).values
        kw = d["b"].where(kept, 0.0); ks = kw.groupby(d["g"]).transform("sum")
        w = (d["gw"] * kw / ks.where(ks > 0)).fillna(0.0).values
        if w.sum() > 0:
            W[t, idx] = w / w.sum()
        held[:] = False; held[idx[kept]] = True
    return W


def ksize(g, q):
    return np.maximum(1, np.round(pd.Series(g).groupby(g).transform("size").values * q))


def gsum(g, b):
    return pd.Series(b).groupby(g).transform("sum").values


rows, REL, WALL = [], {}, {}
for name in NAMES:
    for k_s, s in enumerate(STY):
        Wb = C.weights_from_picks(IPK[s]); base = run_cut(Wb)
        pre, pres, WB2 = {}, {}, np.zeros((T, n), dtype=np.float32)
        for t in range(T0, TS):
            f, w = SEL.select(name, t, k_s)
            if len(f) == 0:
                continue
            idx = IPK[s][t]; b = Wb[t, idx].astype(float)
            sc = neutral(composite(f, w, t, idx), t, idx)
            cuts = np.quantile(MV[t, idx], [1 / 3, 2 / 3])
            g_is = ind[t, idx] * 10 + pd.qcut(pd.Series(MV[t, idx]).rank(method="first"), 3, labels=False).values
            pre[t] = (idx, b, g_is, ind[t, idx], sc)
            sidx = SPK[s][t]; raw = composite(f, w, t, sidx)                     # 范围内: 原始合成分最高的, 只数同指数
            top = sidx[np.argsort(raw, kind="stable")[-len(idx):]]
            ww = np.sqrt(MV[t, top]); WB2[t, top] = ww / ww.sum()
            g_s = ind[t, sidx] * 10 + np.searchsorted(cuts, MV[t, sidx])         # 范围内的股票按指数成分的市值分位点归层
            gi = ind[t, idx] * 10 + np.searchsorted(cuts, MV[t, idx])
            cnt_i, wt_i = pd.Series(1.0, index=gi).groupby(level=0).sum(), pd.Series(b, index=gi).groupby(level=0).sum()
            pres[t] = (sidx, np.sqrt(MV[t, sidx]), g_s, neutral(raw, t, sidx), pd.Series(g_s).map(cnt_i).fillna(0).values, pd.Series(g_s).map(wt_i).fillna(0).values)
        cfgs = {}
        for q, qn in ((5 / 6, "5/6"), (3 / 4, "3/4"), (2 / 3, "2/3"), (1 / 2, "1/2"), (1 / 3, "1/3"), (1 / 4, "1/4"), (1 / 6, "1/6")):
            cfgs[f"成分内·行业×市值分层·保留 {qn}"] = strat_keep({t: (idx, b, g, sc, ksize(g, q), gsum(g, b)) for t, (idx, b, g, gi_, sc) in pre.items()})
        for q, qn in ((1 / 3, "1/3"), (1 / 5, "1/5")):
            cfgs[f"成分内·只按行业分层·保留 {qn}"] = strat_keep({t: (idx, b, gi_, sc, ksize(gi_, q), gsum(gi_, b)) for t, (idx, b, g, gi_, sc) in pre.items()})
        for q, qn in ((1 / 3, "1/3"), (1 / 5, "1/5"), (1 / 10, "1/10")):
            cfgs[f"成分内·不分层·保留 {qn}"] = strat_keep({t: (idx, b, np.zeros(len(idx), dtype=int), sc, np.full(len(idx), max(1, round(len(idx) * q))), np.ones(len(idx))) for t, (idx, b, g, gi_, sc) in pre.items()})
        for x, xn in ((1.0, "相同"), (0.5, "一半")):
            cfgs[f"范围内·行业×市值分层挑选·只数与指数{xn}"] = strat_keep({t: (sidx, bs, gs, scs, np.where(cn_ > 0, np.maximum(1, np.round(cn_ * x)), 0), gw_) for t, (sidx, bs, gs, scs, cn_, gw_) in pres.items()})
        for cn in [c for c in cfgs if c.startswith("成分内")]:                      # 任一成分内配置都可以与风格指数混合来压低回撤 (SPEC.4.32 之四的第二次补充)
            for lam in (0.5, 0.75):
                Wm = ((1 - lam) * Wb + lam * cfgs[cn]).astype(np.float32); Wm[cfgs[cn].sum(axis=1) <= 0] = 0
                cfgs[f"{cn}·与指数混合 {int(lam * 100)}%"] = Wm
        for lam in (0.25, 0.5, 0.75, 1.0):
            W = ((1 - lam) * Wb + lam * WB2).astype(np.float32); W[WB2.sum(axis=1) <= 0] = 0
            cfgs[f"范围内·不分层按原始合成分挑·与指数混合 {int(lam * 100)}%"] = W
        ic = DM[(DM["方案"] == name) & (DM["风格"] == CN[s]) & DM["date"].isin(sig[T0:TR])].set_index("date")
        icw = {"范围内秩相关月胜率%": float((ic["秩相关_去风格"].dropna() > 0).mean() * 100), "成分内秩相关月胜率%": float((ic["秩相关_指数成分内"].dropna() > 0).mean() * 100),
               "范围内原始秩相关月胜率%": float((ic["秩相关_原始"].dropna() > 0).mean() * 100)}
        for cn, W in cfgs.items():
            r = run_cut(W); m, v = RL.rel_metrics(r["net"], base["net"])
            h1, h2 = half(r["net"], base["net"], sig[0], RL.H2), half(r["net"], base["net"], RL.H2, sig[-1] + pd.Timedelta(days=1))
            rows.append({"方案": name, "风格": CN[s], "配置": cn, **m, "月均换手%": float(r["turn"].iloc[1:].mean() * 100), "基准月均换手%": float(base["turn"].iloc[1:].mean() * 100),
                         "前段年化相对%": h1["年化相对%"], "前段相对最大回撤%": h1["相对最大回撤%"], "后段年化相对%": h2["年化相对%"], "后段相对最大回撤%": h2["相对最大回撤%"], **icw})
            REL[(name, CN[s], cn)] = pd.Series(v.values, index=C.exit[T0:TR][-len(v):]); WALL[(name, CN[s], cn)] = W
        print(name, CN[s], "done", flush=True)
TAB = pd.DataFrame(rows)
TAB.round(3).to_csv(OUT / "tier_grid.csv", index=False, encoding="utf-8")

# 三档的取法 (事前写定): 全样本相对最大回撤不超过上限、前后两段相对收益都为正的配置里, 年化相对收益最高者。样本外核对: 只用前段选, 看后段。
tiers, hold_rows = [], []
for name in NAMES:
    for s in STY:
        g = TAB[(TAB["方案"] == name) & (TAB["风格"] == CN[s])]
        for cap in CAPS:
            okc = g[(g["相对最大回撤%"] >= -cap) & (g["前段年化相对%"] > 0) & (g["后段年化相对%"] > 0)]
            pre1 = g[(g["前段相对最大回撤%"] >= -cap) & (g["前段年化相对%"] > 0)]
            oos = pre1.loc[pre1["前段年化相对%"].idxmax()] if len(pre1) else None
            rec = {"方案": name, "风格": CN[s], "档": f"相对回撤 ≤ {int(cap)}%", "有解": bool(len(okc))}
            if len(okc):
                b = okc.loc[okc["年化相对%"].idxmax()]
                rec |= {k: b[k] for k in ("配置", "年化相对%", "相对最大回撤%", "月度跑赢%", "信息比率", "跟踪误差%", "直线拟合优度", "跑输的年份", "最长水下月数", "月均换手%", "前段年化相对%", "后段年化相对%", "前段相对最大回撤%", "后段相对最大回撤%",
                                               "范围内秩相关月胜率%", "成分内秩相关月胜率%")}
                W = WALL[(name, CN[s], b["配置"])][TS - 1]; pos = np.flatnonzero(W > 0)
                for j in pos[np.argsort(-W[pos])][:15]:
                    hold_rows.append({"方案": name, "风格": CN[s], "档": rec["档"], "配置": b["配置"], "股票": C.cols[j], "权重%": round(float(W[j]) * 100, 3)})
                rec["7月末持仓只数"] = int(len(pos))
            if oos is not None:
                rec |= {"样本外: 前段选出的配置": oos["配置"], "样本外: 后段年化相对%": oos["后段年化相对%"], "样本外: 后段相对最大回撤%": oos["后段相对最大回撤%"], "样本外: 后段守住": bool(oos["后段相对最大回撤%"] >= -cap and oos["后段年化相对%"] > 0)}
            tiers.append(rec)
TT = pd.DataFrame(tiers)
TT.round(3).to_csv(OUT / "tier_pick.csv", index=False, encoding="utf-8")
pd.DataFrame(hold_rows).to_csv(OUT / "tier_holdings_latest_top15.csv", index=False, encoding="utf-8")
pd.DataFrame({" | ".join(k): v for k, v in REL.items()}).round(5).to_csv(OUT / "tier_relative_nav.csv", encoding="utf-8")
(OUT / "r17c_summary.json").write_text(json.dumps({"schemes": NAMES, "sample": [str(sig[T0].date()), str(sig[TR - 1].date())], "tiers": json.loads(TT.round(3).to_json(orient="records", force_ascii=False))}, ensure_ascii=False, indent=1), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
TC = {"相对回撤 ≤ 2%": "#2a78d6", "相对回撤 ≤ 5%": "#1baf7a", "相对回撤 ≤ 10%": "#eb6834"}
for name in NAMES:
    fig, axes = plt.subplots(2, len(STY), figsize=(4.8 * len(STY), 9.6))
    for j, s in enumerate(STY):
        ax = axes[0, j]; g = TT[(TT["方案"] == name) & (TT["风格"] == CN[s])]
        for _, r in g.iterrows():
            if not r["有解"]:
                continue
            v = REL[(name, CN[s], r["配置"])]
            ax.plot(v.index, v, color=TC[r["档"]], lw=2.2, label=f"{r['档']}: 每年 {r['年化相对%']:+.1f}% · 回撤 {r['相对最大回撤%']:.1f}% · 跑赢 {r['月度跑赢%']:.0f}%")
        ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=8.6, frameon=False, loc="upper left")
        ax.set_title(f"{CN[s]}: 增强 ÷ 风格指数 (扣费后)", loc="left", fontsize=11.5)
        ax = axes[1, j]; g2 = TAB[(TAB["方案"] == name) & (TAB["风格"] == CN[s])]
        for fam, mk, col in (("成分内·行业×市值分层", "o", "#2a78d6"), ("成分内·只按行业分层", "^", "#1baf7a"), ("成分内·不分层", "D", "#eda100"), ("范围内·行业×市值分层挑选", "P", "#8a5cd6"), ("范围内·不分层", "s", "#eb6834")):
            h = g2[g2["配置"].str.startswith(fam) & (~g2["配置"].str.contains("成分内.*与指数混合"))]
            ax.plot(-h["相对最大回撤%"], h["年化相对%"], marker=mk, color=col, lw=1.0, ms=6.5, label=fam.replace("·", " "))
        for cap in CAPS:
            ax.axvline(cap, color="#9aa1a9", lw=0.9, ls="--")
        ax.axhline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.set_xlabel("相对最大回撤 (%)"); ax.set_ylabel("年化相对收益 (%)")
        ax.set_title(f"{CN[s]}: 各配置的 回撤—收益", loc="left", fontsize=11.5); ax.legend(fontsize=7.6, frameon=False); ax.set_xlim(0, 16)
    fig.suptitle(f"风格增强三档 · 选因子方案「{name}」· {sig[T0].date()} 至 {C.exit[TR - 1].date()}", fontsize=14, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / f"tiers_{NAMES.index(name) + 1}.png", dpi=105)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 40)
show = ["风格", "配置", "年化相对%", "相对最大回撤%", "月度跑赢%", "信息比率", "跟踪误差%", "直线拟合优度", "跑输的年份", "月均换手%", "前段年化相对%", "后段年化相对%", "前段相对最大回撤%", "后段相对最大回撤%"]
for name in NAMES:
    print("\n=====", name); print(TAB[TAB["方案"] == name][show].round(2).to_string(index=False))
    print(TT[TT["方案"] == name].drop(columns=["方案"]).round(2).to_string(index=False))
print("DONE")
