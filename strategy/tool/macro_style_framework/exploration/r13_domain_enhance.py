"""r13 (SPEC.4.22): 分域增强 —— 任意股票池, 三种配因子的办法 (在池内直接评估 / 按池的风格构成映射 / 全市场通用), 对照池内流通市值加权的基准。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enh_lib as EL  # noqa: E402
import port_lib as PL  # noqa: E402
from port_lib import CN, STY  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

BASE = PL.ROUNDS
OUT = BASE / "r13" / "results"
OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx(); FA = EL.Factors()
T, n, T0, NF = C.T, C.n, EL.T0, 40
U, MV, RET, sig, cols = C.U, C.MV, C.RET, C.sig, C.cols
a = MatrixAdapter()


def member(name):
    m = a.get_matrix(f"gild_cn_eq_stock_universe_1d_{name}_member")
    if m.index.nlevels > 1:
        m = m.droplevel([x for x in m.index.names if x != m.index.names[-1]])
    return (PL.L._at(m.reindex(columns=cols), sig, cols, 5).fillna(0).values > 0) & U


ind = C.P["ind"].values
dy = C.P["D"]["L1"].where(C.P["univ"])
POOLS = {"沪深300": member("hs300"), "中证500": member("csi500"), "中证1000": member("csi1000"),
         "高股息池": (dy.ge(dy.quantile(0.80, axis=1), axis=0) & C.P["univ"]).values, "科技池": np.isin(ind, [801080, 801750, 801770, 801760]) & U}
SDOM = {}
for s in STY:
    sc = C.S5[s].where(C.P["univ"])
    SDOM[s] = (sc.ge(sc.quantile(0.70, axis=1), axis=0) & C.P["univ"]).values
IC_style = dict(np.load(BASE / "r12" / "results" / "domain_ic.npz"))          # 五个风格范围 + 全市场 (第三步已算)
icf = OUT / "pool_ic.npz"
if icf.exists():
    IC_pool = dict(np.load(icf))
else:
    IC_pool = {}
    for nm, m in POOLS.items():
        IC_pool[nm] = FA.domain_ic(m, RET); print("秩相关:", nm, flush=True)
    np.savez_compressed(icf, **IC_pool)
TS_style = {t: np.stack([FA.tstat(IC_style[s], t) for s in STY]) for t in range(T0, T)}     # 5 × 因子


def select_mapped(t, mix):
    sc = np.nansum(TS_style[t] * mix[:, None], axis=0)
    sc[np.isnan(TS_style[t]).all(axis=0)] = np.nan
    cand = np.flatnonzero(np.abs(np.nan_to_num(sc)) >= EL.T_MIN)
    cand = cand[np.argsort(-np.abs(sc[cand]), kind="stable")][:NF]
    return cand, np.sign(sc[cand])


def weights(picks):
    return C.weights_from_picks(picks, "mv")


rows, REL, MIX, OVER = [], {}, {}, {}
for nm, pool in POOLS.items():
    base_picks = [np.flatnonzero(pool[t]) if t >= T0 else np.array([], dtype=int) for t in range(T)]
    base = C.run(weights(base_picks), T0)
    mixes, runs, sel = [], {}, {k: [] for k in ("甲 直接法", "乙 风格映射法", "丙 通用法")}
    picks = {k: [np.array([], dtype=int)] * T for k in sel}; nsel = {k: [] for k in sel}
    for t in range(T0, T):
        idx = np.flatnonzero(pool[t]); k_top = max(len(idx) // 3, 20)
        cnt = np.array([(SDOM[s][t] & pool[t]).sum() for s in STY], dtype=float)
        mix = cnt / cnt.sum() if cnt.sum() > 0 else np.full(5, 0.2); mixes.append(mix)
        for key, (fidx, sg) in {"甲 直接法": FA.select(IC_pool[nm], t, NF), "乙 风格映射法": select_mapped(t, mix), "丙 通用法": FA.select(IC_style["all"], t, NF)}.items():
            sel[key].append(set(fidx.tolist()))
            pk = EL.top_by_score(idx, FA.composite(t, fidx, sg, idx), k_top) if len(fidx) else np.array([], dtype=int)
            nsel[key].append(len(fidx))
            picks[key][t] = pk if len(pk) else idx                     # 当月没有任何因子达到 |t| ≥ 2: 不做增强, 持有池基准
    MIX[nm] = dict(zip([CN[s] for s in STY], np.mean(mixes, axis=0).round(3).tolist()))
    OVER[nm] = {"乙与甲入选因子的重合比例": float(np.mean([len(x & y) / max(len(x), 1) for x, y in zip(sel["乙 风格映射法"], sel["甲 直接法"])])),
                "丙与甲入选因子的重合比例": float(np.mean([len(x & y) / max(len(x), 1) for x, y in zip(sel["丙 通用法"], sel["甲 直接法"])])), "池内平均只数": float(np.mean([pool[t].sum() for t in range(T0, T)]))}
    for key in sel:
        r = C.run(weights(picks[key]), T0); runs[key] = r
        dv, dt = PL.diff_t(r["net"], base["net"])
        x = (np.log1p(r["net"]) - np.log1p(base["net"])).dropna(); xn = np.exp(x.cumsum())
        REL[f"{nm}|{key}"] = pd.Series(xn.values, index=C.exit[T0:])
        rows.append({"股票池": nm, "办法": key, "比池基准每年多%": dv, "t": dt, "2015–2020%": PL.diff_t(r["net"].loc[:"2020"], base["net"].loc[:"2020"])[0], "2021–2026%": PL.diff_t(r["net"].loc["2021":], base["net"].loc["2021":])[0],
                     "相对跟踪误差%": float(x.std() * np.sqrt(12) * 100), "信息比率": float(x.mean() / x.std() * np.sqrt(12)), "相对最大回撤%": float((xn / xn.cummax() - 1).min() * 100),
                     "扣费前每年多%": PL.diff_t(r["gross"], base["gross"])[0], "月均换手%": float(r["turn"].iloc[1:].mean() * 100), "基准月均换手%": float(base["turn"].iloc[1:].mean() * 100),
                     "入选因子数(月均)": float(np.mean(nsel[key])), "没有可用因子的月份数": int(np.sum(np.array(nsel[key]) == 0)), "基准对中证全指超额%": PL.perf(base["net"], C.bench.iloc[T0:])["年化超额%"], "增强对中证全指超额%": PL.perf(r["net"], C.bench.iloc[T0:])["年化超额%"]})
    dv, dt = PL.diff_t(runs["乙 风格映射法"]["net"], runs["甲 直接法"]["net"])
    OVER[nm]["乙减甲: 年化%"], OVER[nm]["乙减甲: t"] = dv, dt
    print(nm, "done", flush=True)
TAB = pd.DataFrame(rows)
TAB.round(3).to_csv(OUT / "domain_enhance.csv", index=False, encoding="utf-8")
pd.DataFrame(REL).round(5).to_csv(OUT / "relative_nav.csv", encoding="utf-8")
ok = lambda r: bool(r["比池基准每年多%"] > 0 and r["t"] >= 2 and r["2015–2020%"] > 0 and r["2021–2026%"] > 0)  # noqa: E731
verdict = {k: {r["股票池"]: ok(r) for _, r in g.iterrows()} for k, g in TAB.groupby("办法")}
feasible = bool(sum(verdict["乙 风格映射法"].values()) >= 3 and all(OVER[p]["乙减甲: t"] > -2 for p in POOLS))
(OUT / "r13_summary.json").write_text(json.dumps({"sample": [str(sig[T0].date()), str(sig[-1].date()), int(T - T0)], "table": TAB.round(3).to_dict("records"), "verdict": verdict, "style_mix": MIX, "overlap": OVER,
                                                  "feasible_via_style": feasible}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 3, figsize=(17, 10.5))
KC = {"甲 直接法": ("#14181d", 1.6, "--"), "乙 风格映射法": ("#eb6834", 2.6, "-"), "丙 通用法": ("#2a78d6", 1.4, "-")}
for ax, nm in zip(axes.ravel()[:5], POOLS):
    for key, (c, lw, ls) in KC.items():
        v = REL[f"{nm}|{key}"]; r = TAB[(TAB["股票池"] == nm) & (TAB["办法"] == key)].iloc[0]
        ax.plot(v.index, v, color=c, lw=lw, ls=ls, label=f"{key}: 每年 {r['比池基准每年多%']:+.1f}% (t {r['t']:.1f})")
    ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=8.8, frameon=False, loc="upper left"); ax.set_title(f"{nm}: 增强 ÷ 池基准 (扣费后)", fontsize=11, loc="left")
ax = axes[1, 2]
mm = pd.DataFrame(MIX).T; bot = np.zeros(len(mm))
for s in STY:
    ax.bar(mm.index, mm[CN[s]], bottom=bot, color=PL.COL[s], edgecolor="white", label=CN[s]); bot += mm[CN[s]].values
ax.set_ylim(0, 1); ax.legend(fontsize=8.5, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=5); ax.set_title("各股票池的风格构成 (池内股票落在各风格范围的只数占比)", fontsize=10.5, loc="left")
fig.suptitle("分域增强: 按池的风格构成配因子, 对照在池内直接评估与全市场通用", fontsize=13.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(OUT / "domain_enhance.png", dpi=120)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 30)
print(TAB.round(2).to_string(index=False))
print("判定:", json.dumps(verdict, ensure_ascii=False)); print("经由风格可行:", feasible)
print("风格构成:", json.dumps(MIX, ensure_ascii=False)); print("重合与乙减甲:", json.dumps(OVER, ensure_ascii=False, default=lambda v: round(float(v), 2)))
print("DONE")
