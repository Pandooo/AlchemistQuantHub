"""r18 (SPEC.4.33): 残差增强 —— 风格解释不了的那部分收益, 找能捕捉它的因子, 合成「残差增强因子」, 考核绝对收益 (对冲后)。
残差收益 = 个股持有期收益对五个风格得分回归的残差 (对照: 再扣行业与对数市值)。选因子用第一项定下来的方案 (最大化信息比率加权)。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r18_residual_enhance.py"""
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

R17 = PL.ROUNDS / "r17" / "results"
OUT = PL.ROUNDS / "r18" / "results"
OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx(); FA = EL.Factors()
TS, TR = RL.cut_index(C.sig)
T0, sig, n, T = RL.T0, C.sig, C.n, C.T
U, MV, RET = C.U, C.MV, C.RET
fm = np.load(R17 / "factor_monthly.npz"); LAB = np.load(R17 / "rolling_labels.npz"); ICS = dict(np.load(R17 / "scope_ic.npz"))
ind = np.nan_to_num(C.P["ind"].values, nan=-1).astype(int)
SZ = np.stack([np.nan_to_num(C.S5[s].values.astype(float)) for s in STY], axis=2)
CAPS = (10.0, 15.0, 20.0)


def design(t, idx, ctl):
    X = [np.ones(len(idx)), *SZ[t, idx].T]
    if ctl:
        X += [np.log(MV[t, idx])] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]]
    return np.column_stack(X)


def resid(v, X):
    return v - X @ (np.linalg.pinv(X) @ v)


# 1. 残差收益 (两个口径) 与风格的截面解释比例
RES = {k: np.full((T, n), np.nan) for k in ("只扣五风格", "再扣行业与市值")}
r2 = {k: [] for k in RES}
for t in range(TR):
    idx = np.flatnonzero(U[t] & ~np.isnan(RET[t])); y = RET[t, idx]
    for k, ctl in (("只扣五风格", False), ("再扣行业与市值", True)):
        e = resid(y, design(t, idx, ctl)); RES[k][t, idx] = e
        r2[k].append(1 - e.var() / y.var())
R2 = pd.DataFrame(r2, index=sig[:TR])
print("风格对个股收益截面的解释比例 (月均):", R2.mean().round(4).to_dict(), flush=True)
IC = {"原始收益": fm["IC"]}
for k in RES:
    IC[k] = FA.domain_ic(U, RES[k]); print("因子对残差收益的秩相关:", k, flush=True)
np.savez_compressed(OUT / "residual_ic.npz", **{f"ic{i}": v for i, v in enumerate(IC.values())})

# 2. 三个版本的残差增强因子
VERS = {"甲 按残差选·去风格": ("只扣五风格", False), "乙 按原始收益选·去风格": ("原始收益", False), "丙 按扣行业市值后的残差选·去风格行业市值": ("再扣行业与市值", True)}
SELV, COMP, rows = {}, {}, []
for vn, (ick, ctl) in VERS.items():
    SEL.init(IC[ick], fm["TOP"], fm["BOT"], LAB, ICS, STY, FA.model, FA.R, C.U)
    SELV[vn] = {t: SEL.sel_A7(t) for t in range(T0, TS)}
    COMP[vn] = {}
    for t in range(T0, TS):
        f, w = SELV[vn][t]; idx = np.flatnonzero(U[t])
        R = FA.R[f, t][:, idx].astype(np.float32); ok = ~np.isnan(R)
        raw = (np.where(ok, R - 0.5, 0.0) * w[:, None]).sum(axis=0) / np.abs(w).sum()
        sc = resid(raw, design(t, idx, ctl)); COMP[vn][t] = (idx, sc)
        rec = {"date": sig[t], "版本": vn, "入选个数": int(len(f)), "当月无值的个数": int((~ok.any(axis=1)).sum())}
        if t < TR:
            for nm, y in (("对原始收益", RET[t, idx]), ("对残差收益", RES["只扣五风格"][t, idx])):
                m = ~np.isnan(y)
                rec[f"秩相关_{nm}"] = float(np.corrcoef(pd.Series(sc[m]).rank().values, pd.Series(y[m]).rank().values)[0, 1])
        rows.append(rec)
    print("合成:", vn, flush=True)
DM = pd.DataFrame(rows); DM.to_parquet(OUT / "residual_factor_monthly.parquet")
real = DM[DM["date"].isin(sig[T0:TR])]
ICT = []
for vn, g in real.groupby("版本"):
    for seg, m in (("全样本", g["date"] >= sig[0]), ("前段", g["date"] < RL.H2), ("后段", g["date"] >= RL.H2)):
        a, b = RL.ic_stats(g[m]["秩相关_对原始收益"]), RL.ic_stats(g[m]["秩相关_对残差收益"])
        ICT.append({"版本": vn, "分段": seg, "对原始收益: 均值": a["秩相关均值"], "对原始收益: 信息比率": a["信息比率"], "对原始收益: 月胜率%": a["月胜率%"],
                    "对残差收益: 均值": b["秩相关均值"], "对残差收益: 信息比率": b["信息比率"], "对残差收益: 月胜率%": b["月胜率%"], "当月无值的个数": float(g[m]["当月无值的个数"].mean())})
ICT = pd.DataFrame(ICT); ICT.round(4).to_csv(OUT / "residual_factor_ic.csv", index=False, encoding="utf-8")

# 入选频次最高的因子 (版本甲) 与它们的滚动标签
MAIN = "甲 按残差选·去风格"
freq, labres = np.zeros(FA.F), np.zeros(FA.F)
for t in range(T0, TR):
    f, _ = SELV[MAIN][t]; freq[f] += 1; labres[f] += (LAB["lab"][t][f] == -1)
FT = FA.meta[["code", "category", "origin", "model_type"]].copy(); FT["入选月数"] = freq; FT["入选占比%"] = freq / (TR - T0) * 100
FT["入选时标签为残差型的占比%"] = np.where(freq > 0, labres / np.maximum(freq, 1) * 100, np.nan)
FT = FT.sort_values("入选月数", ascending=False); FT.round(1).to_csv(OUT / "residual_factor_members.csv", index=False, encoding="utf-8")
lab_share = {}
for t in range(T0, TR):
    f, _ = SELV[MAIN][t]; lt = LAB["lab"][t][f]
    for k, nm in [(-1, "残差型")] + [(i, CN[s]) for i, s in enumerate(STY)]:
        lab_share[nm] = lab_share.get(nm, 0) + (lt == k).sum()
tot = sum(lab_share.values()); lab_share = {k: round(v / tot * 100, 1) for k, v in lab_share.items()}

# 3. 组合: 12 个配置 × 三个版本; 对冲 = 多头净收益 − 中证全指全收益
bench = C.bench


def run_cut(W):
    W = W.copy(); W[TR:] = 0
    return C.run(W, T0).iloc[:TR - T0]


def configs(vn):
    it_s, it_i, it_n, it_e = {}, {}, {}, {}
    for t, (idx, sc) in COMP[vn].items():
        mv = MV[t, idx]; b = mv / mv.sum(); bs = np.sqrt(mv) / np.sqrt(mv).sum(); be = np.full(len(idx), 1 / len(idx))
        g = ind[t, idx] * 10 + pd.qcut(pd.Series(mv).rank(method="first"), 3, labels=False).values; gi = ind[t, idx]; z = np.zeros(len(idx), dtype=int)
        it_s[t], it_i[t], it_n[t], it_e[t] = (idx, b, g, sc), (idx, bs, gi, sc), (idx, bs, z, sc), (idx, be, z, sc)
    out = {}
    for q, qn in ((1 / 2, "1/2"), (1 / 3, "1/3"), (1 / 5, "1/5"), (1 / 10, "1/10")):
        out[f"行业×市值分层·市值加权·每层保留 {qn}"] = RL.strat_keep(T, n, {t: (i, b, g, s, RL.ksize(g, q), RL.gsum(g, b)) for t, (i, b, g, s) in it_s.items()})
    for q, qn in ((1 / 5, "1/5"), (1 / 10, "1/10")):
        out[f"只按行业分层·市值平方根加权·保留 {qn}"] = RL.strat_keep(T, n, {t: (i, b, g, s, RL.ksize(g, q), RL.gsum(g, b)) for t, (i, b, g, s) in it_i.items()})
    for q, qn in ((0.20, "20%"), (0.10, "10%"), (0.05, "5%")):
        out[f"不分层·市值平方根加权·取前 {qn}"] = RL.strat_keep(T, n, {t: (i, b, g, s, np.full(len(i), max(1, round(len(i) * q))), np.ones(len(i))) for t, (i, b, g, s) in it_n.items()})
        out[f"不分层·等权·取前 {qn}"] = RL.strat_keep(T, n, {t: (i, b, g, s, np.full(len(i), max(1, round(len(i) * q))), np.ones(len(i))) for t, (i, b, g, s) in it_e.items()})
    return out


def abs_stats(r):
    r = r.dropna(); v = (1 + r).cumprod()
    return {"纯多头年化%": float(v.iloc[-1] ** (12 / len(r)) - 1) * 100, "纯多头最大回撤%": float((v / v.cummax() - 1).min() * 100)}


SX = fm["SX"]
G, HED, WALL = [], {}, {}
for vn in VERS:
    for cn, W in configs(vn).items():
        r = run_cut(W); b = bench.reindex(r.index)
        m, v = RL.rel_metrics(r["net"], b)
        x = np.log1p(r["net"]) - np.log1p(b)
        h1, h2 = RL.rel_metrics(r["net"][r.index < RL.H2], b[r.index < RL.H2])[0], RL.rel_metrics(r["net"][r.index >= RL.H2], b[r.index >= RL.H2])[0]
        yr = x.groupby(x.index.year).sum() * 100
        up = b > 0
        sty = {f"{CN[s]}顺风月均%": float(x[SX[T0:TR, k] > 0].mean() * 100) for k, s in enumerate(STY)} | {f"{CN[s]}逆风月均%": float(x[SX[T0:TR, k] <= 0].mean() * 100) for k, s in enumerate(STY)}
        cyc = bool((yr >= 0).all() and x[up].mean() > 0 and x[~up].mean() > 0 and all(v_ > 0 for v_ in sty.values()))
        G.append({"版本": vn, "配置": cn, "对冲后年化%": m["年化相对%"], "对冲后最大回撤%": m["相对最大回撤%"], "对冲后月胜率%": m["月度跑赢%"], "对冲后信息比率": m["信息比率"], "对冲后波动%": m["跟踪误差%"],
                  "为负的年份": int((yr < 0).sum()), "最差年份%": float(yr.min()), "市场上涨月均%": float(x[up].mean() * 100), "市场下跌月均%": float(x[~up].mean() * 100), "能穿越周期": cyc,
                  "前段对冲后年化%": h1["年化相对%"], "后段对冲后年化%": h2["年化相对%"], "前段对冲后最大回撤%": h1["相对最大回撤%"], "后段对冲后最大回撤%": h2["相对最大回撤%"],
                  "月均换手%": float(r["turn"].iloc[1:].mean() * 100), **abs_stats(r["net"]), **sty, **{f"y{int(y)}": float(val) for y, val in yr.items()}})
        HED[(vn, cn)] = pd.Series(v.values, index=C.exit[T0:TR][-len(v):]); WALL[(vn, cn)] = W
    # 多空: 合成分最高 10% 减最低 10%, 等权, 两边扣费
    Wt, Wb_ = np.zeros((T, n), dtype=np.float32), np.zeros((T, n), dtype=np.float32)
    for t, (idx, sc) in COMP[vn].items():
        k = max(1, round(len(idx) * 0.1)); o = np.argsort(sc, kind="stable")
        Wt[t, idx[o[-k:]]] = 1 / k; Wb_[t, idx[o[:k]]] = 1 / k
    ls = run_cut(Wt)["net"] - run_cut(Wb_)["net"]; lv = (1 + ls).cumprod()
    yr = (np.log1p(ls)).groupby(ls.index.year).sum() * 100
    G.append({"版本": vn, "配置": "多空: 最高 10% 减最低 10% (等权)", "对冲后年化%": float(lv.iloc[-1] ** (12 / len(ls)) - 1) * 100, "对冲后最大回撤%": float((lv / np.maximum.accumulate(np.maximum(lv, 1.0)) - 1).min() * 100),
              "对冲后月胜率%": float((ls > 0).mean() * 100), "对冲后信息比率": float(ls.mean() / ls.std() * np.sqrt(12)), "对冲后波动%": float(ls.std() * np.sqrt(12) * 100), "为负的年份": int((yr < 0).sum()), "最差年份%": float(yr.min()),
              **{f"y{int(y)}": float(val) for y, val in yr.items()}})
    HED[(vn, "多空")] = pd.Series(lv.values, index=C.exit[T0:TR][-len(lv):])
    print("组合:", vn, flush=True)
GT = pd.DataFrame(G); GT.round(3).to_csv(OUT / "residual_grid.csv", index=False, encoding="utf-8")
# 供 r18b (实际收益与 alpha 稳定性, SPEC.4.37) 使用: 主口径 12 个配置的持仓权重与合成分
_cfg = [c for (v, c) in WALL if v == MAIN]
_sc = np.full((T, n), np.nan, dtype=np.float32)
for t, (idx, sc) in COMP[MAIN].items():
    _sc[t, idx] = sc
np.savez_compressed(OUT / "residual_artifacts.npz", W=np.stack([WALL[(MAIN, c)] for c in _cfg]), configs=np.array(_cfg), SC=_sc)

tiers, hold = [], []
for vn in VERS:
    g = GT[(GT["版本"] == vn) & ~GT["配置"].str.startswith("多空")]
    for cap in CAPS:
        okc = g[(g["对冲后最大回撤%"] >= -cap) & (g["前段对冲后年化%"] > 0) & (g["后段对冲后年化%"] > 0)]
        pre1 = g[(g["前段对冲后最大回撤%"] >= -cap) & (g["前段对冲后年化%"] > 0)]
        rec = {"版本": vn, "档": f"对冲后回撤 ≤ {int(cap)}%", "有解": bool(len(okc))}
        if len(okc):
            b = okc.loc[okc["对冲后年化%"].idxmax()]
            rec |= {k: b[k] for k in ("配置", "对冲后年化%", "对冲后最大回撤%", "对冲后月胜率%", "对冲后信息比率", "为负的年份", "最差年份%", "市场上涨月均%", "市场下跌月均%", "能穿越周期", "前段对冲后年化%", "后段对冲后年化%", "月均换手%", "纯多头年化%", "纯多头最大回撤%")}
            W = WALL[(vn, b["配置"])][TS - 1]; pos = np.flatnonzero(W > 0); rec["7月末持仓只数"] = int(len(pos))
            if vn == MAIN:
                for j in pos[np.argsort(-W[pos])][:15]:
                    hold.append({"档": rec["档"], "配置": b["配置"], "股票": C.cols[j], "权重%": round(float(W[j]) * 100, 3)})
        if len(pre1):
            o = pre1.loc[pre1["前段对冲后年化%"].idxmax()]
            rec |= {"样本外: 前段选出的配置": o["配置"], "样本外: 后段对冲后年化%": o["后段对冲后年化%"], "样本外: 后段最大回撤%": o["后段对冲后最大回撤%"], "样本外: 后段守住": bool(o["后段对冲后最大回撤%"] >= -cap and o["后段对冲后年化%"] > 0)}
        tiers.append(rec)
TT = pd.DataFrame(tiers); TT.round(3).to_csv(OUT / "residual_tier_pick.csv", index=False, encoding="utf-8")
pd.DataFrame(hold).to_csv(OUT / "residual_holdings_latest_top15.csv", index=False, encoding="utf-8")
pd.DataFrame({" | ".join(k): v for k, v in HED.items()}).round(5).to_csv(OUT / "residual_hedged_nav.csv", encoding="utf-8")
summ = {"sample": [str(sig[T0].date()), str(sig[TR - 1].date())], "style_r2_mean": R2.mean().round(4).to_dict(), "ic": json.loads(ICT.round(4).to_json(orient="records", force_ascii=False)),
        "label_share_of_selected_%": lab_share, "top_members": json.loads(FT.head(25).round(1).to_json(orient="records", force_ascii=False)), "model_share_of_selected_%": float((freq * FA.model).sum() / freq.sum() * 100),
        "tiers": json.loads(TT.round(3).to_json(orient="records", force_ascii=False)),
        "dead_slots_last": {str(sig[t].date()): int(DM[(DM["date"] == sig[t]) & (DM["版本"] == MAIN)]["当月无值的个数"].iloc[0]) for t in (TS - 2, TS - 1)}}
(OUT / "r18_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
TC = {"对冲后回撤 ≤ 10%": "#2a78d6", "对冲后回撤 ≤ 15%": "#1baf7a", "对冲后回撤 ≤ 20%": "#eb6834"}
fig, axes = plt.subplots(1, 3, figsize=(24, 6.6))
ax = axes[0]; g = TT[TT["版本"] == MAIN]
for _, r in g.iterrows():
    if r["有解"]:
        v = HED[(MAIN, r["配置"])]
        ax.plot(v.index, v, color=TC[r["档"]], lw=2.3, label=f"{r['档']}: 年化 {r['对冲后年化%']:+.1f}% · 回撤 {r['对冲后最大回撤%']:.1f}% · 月胜率 {r['对冲后月胜率%']:.0f}%\n   {r['配置']}")
v = HED[(MAIN, "多空")]; ax.plot(v.index, v, color="#9aa1a9", lw=1.6, ls="--", label="多空 (最高 10% 减最低 10%)")
ax.set_yscale("log"); ax.grid(alpha=0.25, which="both"); ax.legend(fontsize=8.8, frameon=False, loc="upper left")
ax.set_title("残差增强因子: 多头减中证全指 的净值 (扣费后, 对数坐标)", loc="left", fontsize=12)
ax = axes[1]
g2 = GT[(GT["版本"] == MAIN) & ~GT["配置"].str.startswith("多空")]
for fam, mk, col in (("行业×市值分层", "o", "#2a78d6"), ("只按行业分层", "^", "#1baf7a"), ("不分层·市值平方根加权", "D", "#eda100"), ("不分层·等权", "s", "#eb6834")):
    h = g2[g2["配置"].str.startswith(fam)]
    ax.plot(-h["对冲后最大回撤%"], h["对冲后年化%"], marker=mk, color=col, lw=1.0, ms=7, label=fam.replace("·", " "))
for cap in CAPS:
    ax.axvline(cap, color="#9aa1a9", lw=0.9, ls="--")
ax.grid(alpha=0.25); ax.set_xlabel("对冲后最大回撤 (%)"); ax.set_ylabel("对冲后年化 (%)"); ax.legend(fontsize=9, frameon=False)
ax.set_title("12 个配置的 回撤—收益", loc="left", fontsize=12)
ax = axes[2]
ycols = sorted(c for c in GT.columns if c.startswith("y2"))
wbar = 0.27
for i, (_, r) in enumerate(g.iterrows()):
    if r["有解"]:
        row = GT[(GT["版本"] == MAIN) & (GT["配置"] == r["配置"])].iloc[0]
        ax.bar(np.arange(len(ycols)) + (i - 1) * wbar, [row[c] for c in ycols], wbar, color=TC[r["档"]], label=r["档"])
ax.set_xticks(np.arange(len(ycols))); ax.set_xticklabels([c[1:] for c in ycols]); ax.axhline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=9, frameon=False)
ax.set_title("分年度的对冲后收益 (%)", loc="left", fontsize=12)
fig.suptitle(f"残差增强 (按残差收益选因子、合成分去掉五风格) · {sig[T0].date()} 至 {C.exit[TR - 1].date()}", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "residual_enhance.png", dpi=105)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 60); pd.set_option("display.max_colwidth", 40)
print(ICT.round(3).to_string(index=False))
print(GT[["版本", "配置", "对冲后年化%", "对冲后最大回撤%", "对冲后月胜率%", "对冲后信息比率", "为负的年份", "最差年份%", "市场上涨月均%", "市场下跌月均%", "能穿越周期", "前段对冲后年化%", "后段对冲后年化%", "月均换手%", "纯多头年化%", "纯多头最大回撤%"]].round(2).to_string(index=False))
print(TT.round(2).to_string(index=False))
print("入选因子的滚动标签分布 %:", lab_share, "| 模型类占入选的 %:", round(summ["model_share_of_selected_%"], 1))
print(FT.head(25).round(1).to_string(index=False))
print("DONE")
