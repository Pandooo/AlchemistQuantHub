"""r12 (SPEC.4.21): 多因子风格增强 —— 在每个风格的范围 (得分最高 30%) 内, 用在该范围内有效的因子合成打分, 取头部三分之一;
对照风格指数 (得分最高 10%)。只数与加权方式相同, 差别只在「范围内怎么挑」。个股层面扣费。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enh_lib as EL  # noqa: E402
import port_lib as PL  # noqa: E402
from port_lib import CN, COL, STY  # noqa: E402

BASE = PL.ROUNDS
OUT = BASE / "r12" / "results"
OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx(); FA = EL.Factors()
T, n, T0 = C.T, C.n, EL.T0
assert FA.T == T and FA.n == n
U, MV, RET = C.U, C.MV, C.RET
picks_idx = {s: C.E.picks(C.S5[s]) for s in STY}
WS = {s: C.weights_from_picks(picks_idx[s]) for s in STY}
DOM = {}
for s in STY:
    sc = C.S5[s].where(C.P["univ"])
    DOM[s] = (sc.ge(sc.quantile(0.70, axis=1), axis=0) & C.P["univ"]).values
DOM["all"] = U
icf = OUT / "domain_ic.npz"
if icf.exists():
    IC = dict(np.load(icf))
else:
    IC = {}
    for d, m in DOM.items():
        IC[d] = FA.domain_ic(m, RET); print("秩相关:", d, flush=True)
    np.savez_compressed(icf, **IC)
# 第二步的滚动标签 (标签法用)
lab = pd.read_parquet(BASE / "r11" / "results" / "rolling_labels.parquet")
code_pos = {c: i for i, c in enumerate(FA.codes)}
lab["fi"] = lab["code"].map(code_pos); lab = lab.dropna(subset=["fi"]); lab["fi"] = lab["fi"].astype(int)
LAB = {d: g for d, g in lab.groupby("date")}
SPCT = {s: C.S5[s].where(C.P["univ"]).rank(axis=1, pct=True).values for s in STY}


def build(s, method, N, exclude=None):
    """返回 增强组合的月度持仓 (序号数组的列表) 与每月入选因子数。"""
    out, nf = [np.array([], dtype=int)] * T, []
    k_style = STY.index(s)
    for t in range(T0, T):
        idx = np.flatnonzero(DOM[s][t])
        if method == "域内":
            fidx, sg = FA.select(IC[s], t, N, exclude)
        elif method == "通用":
            fidx, sg = FA.select(IC["all"], t, N, exclude)
        else:                                                   # 标签法: 滚动标签为该风格正向的因子, 按标准化系数取前 N 个; 方向用标签里的因子方向
            g = LAB.get(C.sig[t])
            if g is None:
                nf.append(0); continue
            g = g[(g["label"] == k_style) & (g["sign"] > 0)].sort_values(f"sb_{s}", ascending=False).head(N)
            fidx, sg = g["fi"].values, g["direction"].values.astype(float)
        nf.append(len(fidx))
        sc = FA.composite(t, fidx, sg, idx)
        out[t] = EL.top_by_score(idx, sc, len(picks_idx[s][t]))
    return out, float(np.mean(nf)) if nf else 0.0


def evaluate(s, picks, base):
    W = C.weights_from_picks(picks)
    r = C.run(W, T0)
    dv, dt = PL.diff_t(r["net"], base["net"])
    x = (np.log1p(r["net"]) - np.log1p(base["net"])).dropna(); xn = np.exp(x.cumsum())
    pur = float(np.mean([np.nanmean(SPCT[s][t, picks[t]]) for t in range(T0, T) if len(picks[t])]))
    return r, {"年化超额(对中证全指)%": PL.perf(r["net"], C.bench.iloc[T0:])["年化超额%"], "对风格指数年化差%": dv, "t": dt, "跟踪误差%": float(x.std() * np.sqrt(12) * 100),
               "信息比率": float(x.mean() / x.std() * np.sqrt(12)), "相对最大回撤%": float((xn / xn.cummax() - 1).min() * 100), "2015–2020%": PL.diff_t(r["net"].loc[:"2020"], base["net"].loc[:"2020"])[0],
               "2021–2026%": PL.diff_t(r["net"].loc["2021":], base["net"].loc["2021":])[0], "扣费前年化差%": PL.diff_t(r["gross"], base["gross"])[0], "月均换手%": float(r["turn"].iloc[1:].mean() * 100),
               "年费用%": float(r["turn"].iloc[1:].mean() * 24 * PL.COST * 100), "持仓风格分位": pur}


rows, RUNS, PICKS = [], {}, {}
BASE_RUN = {s: C.run(WS[s], T0) for s in STY}
base_pur = {s: float(np.mean([np.nanmean(SPCT[s][t, picks_idx[s][t]]) for t in range(T0, T)])) for s in STY}
VARIANTS = [("域内", 20, None), ("域内", 40, None), ("域内", 80, None), ("通用", 20, None), ("通用", 40, None), ("通用", 80, None), ("标签", 40, None), ("域内·剔除模型类", 40, FA.model)]
for s in STY:
    for method, N, exc in VARIANTS:
        pk, nf = build(s, method.split("·")[0], N, exc)
        r, m = evaluate(s, pk, BASE_RUN[s])
        RUNS[(s, method, N)] = r; PICKS[(s, method, N)] = pk
        rows.append({"风格": CN[s], "选因子办法": method, "因子数": N, "实际入选因子数(月均)": nf, **m})
        print(CN[s], method, N, {k: round(v, 2) for k, v in m.items()}, flush=True)
TAB = pd.DataFrame(rows)
TAB.round(3).to_csv(OUT / "style_enhance.csv", index=False, encoding="utf-8")
main = TAB[(TAB["选因子办法"] == "域内") & (TAB["因子数"] == 40)].set_index("风格")
ok = lambda r: bool(r["对风格指数年化差%"] > 0 and r["t"] >= 2 and r["2015–2020%"] > 0 and r["2021–2026%"] > 0)  # noqa: E731
verdict = {s: ok(main.loc[s]) for s in main.index}
# 组合层: 五个增强等权 / 12 个月强弱轮动, 对照未增强
d = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
cal = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1
lx = np.log1p(cal[STY]).sub(np.log1p(cal["bench"]), axis=0)
lx.index = [C.sig[C.sig <= i][-1] if (C.sig <= i).any() else i for i in lx.index]
m12 = lx[~lx.index.duplicated()].reindex(C.sig).rolling(12).sum()
A_ew = np.full((T, 5), 0.2); A_m12 = np.zeros((T, 5))
for t in range(T0, T):
    A_m12[t, np.argsort(m12.iloc[t].values)[-2:]] = 0.5
WE = {s: C.weights_from_picks(PICKS[(s, "域内", 40)]) for s in STY}


def mix(A, Wd):
    W = np.zeros((T, n), dtype=np.float32)
    for j, s in enumerate(STY):
        W += A[:, j][:, None].astype(np.float32) * Wd[s]
    return C.run(W, T0)


combo = {}
for nm, A in (("五风格等权", A_ew), ("过去 12 个月最强的 2 个", A_m12)):
    p, e = mix(A, WS), mix(A, WE)
    dv, dt = PL.diff_t(e["net"], p["net"])
    combo[nm] = {"未增强": PL.perf(p["net"], C.bench.iloc[T0:]), "增强": PL.perf(e["net"], C.bench.iloc[T0:]), "增强减未增强%": dv, "t": dt,
                 "前段%": PL.diff_t(e["net"].loc[:"2020"], p["net"].loc[:"2020"])[0], "后段%": PL.diff_t(e["net"].loc["2021":], p["net"].loc["2021":])[0]}
    RUNS[("combo", nm, "plain")], RUNS[("combo", nm, "enh")] = p, e
summ = {"sample": [str(C.sig[T0].date()), str(C.sig[-1].date()), int(T - T0)], "n_factors_total": int(FA.F), "n_model_type": int(FA.model.sum()), "table": TAB.round(3).to_dict("records"), "verdict_domain_40": verdict,
        "n_pass": int(sum(verdict.values())), "style_index_purity": base_pur, "combo": combo}
(OUT / "r12_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
REL = pd.DataFrame({f"{CN[s]}|{m}|{N}": np.exp((np.log1p(RUNS[(s, m, N)]["net"]) - np.log1p(BASE_RUN[s]["net"])).cumsum()) for s in STY for m, N, _ in VARIANTS})
REL.index = C.exit[T0:]; REL.round(5).to_csv(OUT / "relative_nav.csv", encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 3, figsize=(17, 10.5))
LS = {("域内", 20): ("-", 1.2, 0.7), ("域内", 40): ("-", 2.6, 1.0), ("域内", 80): ("-", 1.2, 0.45), ("通用", 40): ("--", 1.6, 1.0), ("标签", 40): (":", 1.6, 1.0), ("域内·剔除模型类", 40): ("-.", 1.4, 1.0)}
LAB_ = {("域内", 20): "范围内有效的 20 个", ("域内", 40): "范围内有效的 40 个", ("域内", 80): "范围内有效的 80 个", ("通用", 40): "全市场通用的 40 个", ("标签", 40): "标签属于该风格的 40 个", ("域内·剔除模型类", 40): "范围内有效 40 个, 剔除模型类"}
for ax, s in zip(axes.ravel()[:5], STY):
    for (m, N), (ls, lw, al) in LS.items():
        v = REL[f"{CN[s]}|{m}|{N}"]
        ax.plot(v.index, v, color=COL[s] if m.startswith("域内") else ("#14181d" if m == "通用" else "#7a838d"), ls=ls, lw=lw, alpha=al, label=LAB_[(m, N)])
    r = main.loc[CN[s]]
    ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.set_title(f"{CN[s]}: 增强 ÷ 风格指数 (40 个: 每年 {r['对风格指数年化差%']:+.1f}%, t {r['t']:.1f})", fontsize=11, loc="left")
    if s == "lvd":
        ax.legend(fontsize=8, frameon=False, loc="upper left")
ax = axes[1, 2]
bn = (1 + C.bench.iloc[T0:]).cumprod().values
for nm, c in (("五风格等权", "#7a838d"), ("过去 12 个月最强的 2 个", "#eb6834")):
    for kind, ls, lw in (("plain", "--", 1.5), ("enh", "-", 2.4)):
        v = (1 + RUNS[("combo", nm, kind)]["net"]).cumprod().values / bn
        ax.plot(C.exit[T0:], v, color=c, ls=ls, lw=lw, label=f"{nm}{' + 增强' if kind == 'enh' else ''}")
ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=8.5, frameon=False, loc="upper left"); ax.set_title("组合层: 相对中证全指的净值 (扣费后)", fontsize=11, loc="left")
fig.suptitle("多因子风格增强: 在风格范围内用有效因子选股, 对照风格指数 (扣费后)", fontsize=13.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(OUT / "style_enhance.png", dpi=120)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 30); pd.set_option("display.max_rows", 100)
print(TAB.round(2).to_string(index=False))
print("判定(范围内 40 个):", verdict, "| 风格指数纯度:", {CN[k]: round(v, 3) for k, v in base_pur.items()})
print("组合层:", json.dumps({k: {a: (b if not isinstance(b, dict) else {x: round(y, 2) for x, y in b.items() if x in ("年化超额%", "超额最大回撤%", "信息比率")}) for a, b in v.items()} for k, v in combo.items()}, ensure_ascii=False, default=lambda v: round(float(v), 2)))
print("DONE")
