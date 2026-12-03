"""r10 (SPEC.4.19): 风格轮动策略 —— 五条风格指数之间按相对强弱换仓, 个股层面扣费。对照: 五风格等权。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_lib as PL  # noqa: E402
from port_lib import CN, COL, STY  # noqa: E402

OUT = PL.ROUNDS / "r10" / "results"
OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx()
WS = C.style_weights()
sig, T = C.sig, C.T
# 信号: 风格指数自然月超额 (月末已知)
d = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
cal = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1
lx = np.log1p(cal[STY]).sub(np.log1p(cal["bench"]), axis=0)
lx.index = [sig[sig <= i][-1] if (sig <= i).any() else i for i in lx.index]
lx = lx[~lx.index.duplicated()].reindex(sig)
m1, m12 = lx, lx.rolling(12).sum()
r1, r12 = m1.rank(axis=1), m12.rank(axis=1)
comb = r1 + r12 + r12 / 100                                   # 名次相加; 相同时看 12 个月
START = int(np.flatnonzero(m12.notna().all(axis=1).values)[0])


def top(score: pd.DataFrame, k: int) -> np.ndarray:
    A = np.zeros((T, len(STY)))
    for t in range(START, T):
        o = np.argsort(score.iloc[t].values)[-k:]
        A[t, o] = 1 / k
    return A


def tilt(score: pd.DataFrame) -> np.ndarray:
    A = np.zeros((T, len(STY)))
    for t in range(START, T):
        A[t] = score.iloc[t].rank().values / 15
    return A


ew = np.zeros((T, len(STY))); ew[START:] = 0.2
# 单个风格指数持有期收益 (毛), 用于「上限」与分解
sret = pd.DataFrame({s: C.run(WS[s], START)["gross"] for s in STY})
best = np.zeros((T, len(STY)))
for t in range(START, T):
    best[t, int(np.argmax(sret.loc[sig[t]].values))] = 1
RULES = {"EW 五风格等权": ew, "M1 过去 1 个月最强的 2 个": top(m1, 2), "M12 过去 12 个月最强的 2 个": top(m12, 2), "C2 合成, 持有 2 个": top(comb, 2), "C1 合成, 持有 1 个": top(comb, 1),
         "CT 合成, 按名次倾斜": tilt(comb), "M1 最强的 1 个": top(m1, 1), "M12 最强的 1 个": top(m12, 1), "上限 (事后最好的 1 个)": best}
RES = {}
for nm, A in RULES.items():
    W = np.zeros((T, C.n), dtype=np.float32)
    for j, s in enumerate(STY):
        W += A[:, j][:, None].astype(np.float32) * WS[s]
    RES[nm] = C.run(W, START)
    print(nm, "done", flush=True)
# 对照: 与规则「平均持有比例相同」的静态组合 —— 把「择时」与「长期多配某个风格」分开 (描述性)
STATIC = {}
for nm in ("M12 过去 12 个月最强的 2 个", "C2 合成, 持有 2 个", "CT 合成, 按名次倾斜", "M12 最强的 1 个", "M1 最强的 1 个"):
    avg = RULES[nm][START:].mean(axis=0)
    W = np.zeros((T, C.n), dtype=np.float32)
    for j, s in enumerate(STY):
        W[START:] += np.float32(avg[j]) * WS[s][START:]
    STATIC[nm] = (C.run(W, START), {CN[s]: round(float(avg[j]), 3) for j, s in enumerate(STY)})
bench = C.bench.iloc[START:]
ewn, ewg = RES["EW 五风格等权"]["net"], RES["EW 五风格等权"]["gross"]
rows = []
for nm, r in RES.items():
    p_net, p_gross = PL.perf(r["net"], bench), PL.perf(r["gross"], bench)
    dv, dt = PL.diff_t(r["net"], ewn)
    seg = {}
    for lab, (a, b) in {"2011–2017": ("2010", "2017"), "2018–2026": ("2018", "2026"), "2013 起": ("2013", "2026")}.items():
        seg[f"{lab} 对等权%"] = PL.diff_t(r["net"].loc[a:b], ewn.loc[a:b])[0]
        seg[f"{lab} 超额%"] = PL.perf(r["net"].loc[a:b], bench.loc[a:b])["年化超额%"]
        seg[f"{lab} 超额回撤%"] = PL.perf(r["net"].loc[a:b], bench.loc[a:b])["超额最大回撤%"]
    rows.append({"规则": nm, **{k: p_net[k] for k in ("年化收益%", "年化波动%", "最大回撤%", "年化超额%", "跟踪误差%", "信息比率", "超额最大回撤%", "超额t")}, "扣费前年化超额%": p_gross["年化超额%"],
                 "月均换手(单边)%": float(r["turn"].iloc[1:].mean() * 100), "年费用%": float(r["turn"].iloc[1:].mean() * 12 * 2 * PL.COST * 100), "对等权年化差%": dv, "对等权t": dt,
                 "跑赢等权的月份占比%": float((r["net"] > ewn).mean() * 100), **seg})
TAB = pd.DataFrame(rows).set_index("规则")
TAB.round(3).to_csv(OUT / "rotation_rules.csv", encoding="utf-8")
NAV = pd.DataFrame({nm: (1 + r["net"]).cumprod() for nm, r in RES.items()}); NAV["中证全指全收益"] = (1 + bench).cumprod()
NAV.index = C.exit[START:]
NAV.round(5).to_csv(OUT / "rotation_nav.csv", encoding="utf-8")
hold = pd.DataFrame(RULES["C2 合成, 持有 2 个"][START:], index=sig[START:], columns=[CN[s] for s in STY])
hold.to_csv(OUT / "c2_holdings.csv", encoding="utf-8")
ok = lambda n: bool(TAB.loc[n, "对等权年化差%"] > 0 and TAB.loc[n, "对等权t"] >= 2 and TAB.loc[n, "2011–2017 对等权%"] > 0 and TAB.loc[n, "2018–2026 对等权%"] > 0)  # noqa: E731
verdict = {n: ok(n) for n in TAB.index if not n.startswith(("EW", "上限"))}
timing = {}
for nm, (r_, avg) in STATIC.items():
    dv, dt = PL.diff_t(RES[nm]["net"], r_["net"])
    timing[nm] = {"平均持有比例": avg, "静态同比例组合的年化超额%": PL.perf(r_["net"], bench)["年化超额%"], "规则减静态: 年化%": dv, "t": dt,
                  "前段%": PL.diff_t(RES[nm]["net"].loc[:"2017"], r_["net"].loc[:"2017"])[0], "后段%": PL.diff_t(RES[nm]["net"].loc["2018":], r_["net"].loc["2018":])[0]}
pd.DataFrame(timing).T.to_csv(OUT / "timing_vs_static.csv", encoding="utf-8")
summ = {"sample": [str(sig[START].date()), str(sig[-1].date()), int(T - START)], "table": TAB.reset_index().round(3).to_dict("records"), "verdict": verdict, "timing_vs_static": timing,
        "style_hold_share_C2": hold.gt(0).mean().round(3).to_dict(), "single_style_net": {CN[s]: PL.perf(C.run(WS[s], START)["net"], bench) for s in STY},
        "single_style_turnover_pct": {CN[s]: float(C.run(WS[s], START)["turn"].iloc[1:].mean() * 100) for s in STY}}
(OUT / "r10_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
N0 = pd.concat([pd.DataFrame(1.0, index=[C.P["entry"][START]], columns=NAV.columns), NAV])
fmt = FuncFormatter(lambda v, _: f"{v:g}")
fig, axes = plt.subplots(3, 1, figsize=(12, 13), gridspec_kw={"height_ratios": [2.6, 2.0, 0.9]}, sharex=True)
SHOW = {"EW 五风格等权": ("#7a838d", 2.0, "--"), "M1 过去 1 个月最强的 2 个": ("#2a78d6", 1.4, "-"), "M12 过去 12 个月最强的 2 个": ("#1baf7a", 1.4, "-"), "C2 合成, 持有 2 个": ("#eb6834", 2.4, "-"),
        "C1 合成, 持有 1 个": ("#8a5cd6", 1.2, "-"), "CT 合成, 按名次倾斜": ("#eda100", 1.4, "-")}
ax = axes[0]
for nm, (c, lw, ls) in SHOW.items():
    ax.plot(N0.index, N0[nm] / N0["中证全指全收益"], color=c, lw=lw, ls=ls, label=nm)
ax.axhline(1, color="#b9bec4", lw=0.8); ax.set_yscale("log"); ax.yaxis.set_major_formatter(fmt); ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: "")); ax.set_yticks([1, 1.5, 2, 3, 4, 6])
ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left", ncol=2); ax.set_title("相对中证全指全收益的净值 (扣费后; 对数坐标)", fontsize=11.5, loc="left")
ax = axes[1]
for nm, (c, lw, ls) in SHOW.items():
    if nm.startswith("EW"):
        continue
    ax.plot(N0.index, N0[nm] / N0["EW 五风格等权"], color=c, lw=lw, label=nm)
ax.axhline(1, color="#14181d", lw=0.9); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left", ncol=2); ax.set_title("相对「五风格等权」的净值 (扣费后) —— 轮动有没有用看这张", fontsize=11.5, loc="left")
ax = axes[2]
hp = hold.copy(); hp.index = C.P["entry"][START:]; bot = np.zeros(len(hp))
for s in STY:
    ax.bar(hp.index, hp[CN[s]], bottom=bot, width=25, color=COL[s], label=CN[s]); bot += hp[CN[s]].values
ax.set_ylim(0, 1); ax.set_yticks([0, 0.5, 1]); ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.3), ncol=5, fontsize=9, frameon=False); ax.set_title("C2 每月持有的两个风格", fontsize=11, loc="left")
fig.suptitle("风格轮动策略: 按相对强弱在五个风格之间换仓", fontsize=13.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.98)); fig.savefig(OUT / "style_rotation.png", dpi=125)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 40)
print(TAB.round(2).T.to_string())
print("判定:", verdict); print("C2 持有占比:", summ["style_hold_share_C2"]); print("单风格换手%:", {k: round(v, 1) for k, v in summ["single_style_turnover_pct"].items()})
print("单风格(扣费后):", {k: {a: round(b, 1) for a, b in v.items() if a in ("年化超额%", "超额最大回撤%")} for k, v in summ["single_style_net"].items()})
print("择时对静态:", json.dumps(timing, ensure_ascii=False, default=lambda v: round(float(v), 2)))
print("DONE")
