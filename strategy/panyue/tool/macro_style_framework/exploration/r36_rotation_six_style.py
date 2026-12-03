"""第三十六轮 (SPEC.4.68): 六风格、数据延长后重新检验风格轮动。规则与口径沿用第十轮 (r10_style_rotation.py) 与第二十九轮的开关 (r29_rotation.py), 不新增、不调参。
主判定六个风格; 原五个风格 (小微已改名) 只作衔接。信号止于 2026-09-30 (最后一期了结于 2026-11-02)。
判定: 对等权 (年化差 > 0、t ≥ 2、2011–2017 与 2018–2026 两段都为正) 且 对同平均持仓的静态组合 (t ≥ 2、两段都为正)。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r36_rotation_six_style.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_lib as PL  # noqa: E402
from port_lib import CN, COL, STY  # noqa: E402

assert PL.L.LIVE, "须在延伸模式下运行 (STYLE_LIVE=1)"
OUT = PL.ROUNDS / "r36" / "results"; OUT.mkdir(parents=True, exist_ok=True)
END = pd.Timestamp("2026-09-30"); NEW0 = pd.Timestamp("2026-07-31")       # 研究之后的新数据: 信号 7 月末起
C = PL.Ctx(); WS = C.style_weights(); sig, T = C.sig, C.T
TR = int(np.searchsorted(sig.values, np.datetime64(END), side="right"))
assert sig[TR - 1] == END, sig[TR - 1]
NOW = T - 1                                                                 # 10 月末信号: 只报会持有什么

d = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
cal = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1
LX = np.log1p(cal[STY]).sub(np.log1p(cal["bench"]), axis=0)
LX.index = [sig[sig <= i][-1] if (sig <= i).any() else i for i in LX.index]
LX = LX[~LX.index.duplicated()].reindex(sig)

# 第二十九轮的预期打分 (闸门通过的量; 只有低波红利与国家有)
R29 = PL.ROUNDS / "r29" / "results"
X = pd.read_csv(R29 / "expectation_vars.csv", index_col=0, parse_dates=True)
G = pd.read_csv(R29 / "gate_pairs.csv"); G = G[G["通过"]]
KEY = {v: k for k, v in CN.items()}
VARS = {s: [] for s in STY}
for _, r in G.iterrows():
    VARS[KEY[r["风格"]]].append((r["键"], 1 if r["事前方向"] == "+" else -1))
Xs = X.reindex([t + pd.offsets.MonthEnd(0) for t in sig]); Xs.index = sig
zexp = lambda s: (s - s.expanding(36).mean()) / s.expanding(36).std()  # noqa: E731
SCORE = pd.DataFrame(0.0, index=sig, columns=STY)
for s, lst in VARS.items():
    if lst:
        SCORE[s] = pd.concat([zexp(Xs[k]) * g for k, g in lst], axis=1).mean(axis=1, skipna=True)
bench_all = C.bench


def evaluate(sty: list[str], tag: str) -> dict:
    n = len(sty); lx = LX[sty]; m1, m12 = lx, lx.rolling(12).sum()
    comb = m1.rank(axis=1) + m12.rank(axis=1) + m12.rank(axis=1) / 100
    start = int(np.flatnonzero(m12.notna().all(axis=1).values)[0])

    def top(score, k):
        A = np.zeros((T, n))
        for t in range(start, T):
            A[t, np.argsort(score.iloc[t].values)[-k:]] = 1 / k
        return A

    def tilt(score):
        A = np.zeros((T, n))
        for t in range(start, T):
            A[t] = score.iloc[t].rank().values / (n * (n + 1) / 2)
        return A

    def switch():
        A = top(m12, 2); sc = SCORE[sty]
        for t in range(start, T):
            sel = A[t] > 0
            if (np.nan_to_num(sc.iloc[t].values[sel]) < 0).any():
                A[t] = 1 / n
        return A

    ew = np.zeros((T, n)); ew[start:] = 1 / n
    rules = {"等权": ew, "过去 1 个月最强 2 个": top(m1, 2), "过去 12 个月最强 2 个": top(m12, 2), "名次合成 · 持有 2 个": top(comb, 2), "名次合成 · 持有 1 个": top(comb, 1),
             "名次合成 · 按名次倾斜": tilt(comb), "过去 1 个月最强 1 个": top(m1, 1), "过去 12 个月最强 1 个": top(m12, 1), "开关 · 12 个月最强 2 个或等权": switch()}

    def run(A):
        W = np.zeros((T, C.n), dtype=np.float32)
        for j, s in enumerate(sty):
            W += A[:, j][:, None].astype(np.float32) * WS[s]
        W[TR:] = 0
        return C.run(W, start).iloc[:TR - start]

    res = {nm: run(A) for nm, A in rules.items()}
    bench = bench_all.iloc[start:TR]; ewn = res["等权"]["net"]
    rows, static_nav, hold_avg = [], {}, {}
    for nm, A in rules.items():
        net = res[nm]["net"]; avg = A[start:TR].mean(axis=0); hold_avg[nm] = {CN[s]: round(float(avg[j]), 3) for j, s in enumerate(sty)}
        S = np.zeros_like(A); S[start:TR] = avg; sn = run(S)["net"]; static_nav[nm] = sn
        p = PL.perf(net, bench); dve, dte = PL.diff_t(net, ewn); dvs, dts = PL.diff_t(net, sn)
        seg = {}
        for lab, (a, b) in {"2011–2017": ("2010", "2017"), "2018–2026": ("2018", "2026")}.items():
            seg[f"{lab}对等权%"] = PL.diff_t(net.loc[a:b], ewn.loc[a:b])[0]; seg[f"{lab}对静态%"] = PL.diff_t(net.loc[a:b], sn.loc[a:b])[0]
        new = net.loc[NEW0:] - ewn.loc[NEW0:]
        y26 = net.loc["2026"]; e26 = ewn.loc["2026"]
        ok = None
        if nm != "等权":
            ok = bool(dve > 0 and dte >= 2 and seg["2011–2017对等权%"] > 0 and seg["2018–2026对等权%"] > 0 and dts >= 2 and seg["2011–2017对静态%"] > 0 and seg["2018–2026对静态%"] > 0)
        rows.append({"风格范围": tag, "规则": nm, "年化超额%": p["年化超额%"], "信息比率": p["信息比率"], "超额最大回撤%": p["超额最大回撤%"], "对等权%": dve, "对等权t": dte,
                     "对静态%": dvs, "对静态t": dts, **seg, "月均换手%": float(res[nm]["turn"].iloc[1:].mean() * 100),
                     "2026年对等权%": float(((1 + y26).prod() - (1 + e26).prod()) * 100), **{f"新数据 {k.strftime('%Y-%m')} 信号 对等权%": float(v * 100) for k, v in new.items()},
                     "成立": ok})
    now = {nm: {CN[s]: round(float(A[NOW, j]), 3) for j, s in enumerate(sty) if A[NOW, j] > 0} for nm, A in rules.items() if nm != "等权"}
    return {"tab": pd.DataFrame(rows), "res": res, "static": static_nav, "rules": rules, "start": start, "hold_avg": hold_avg, "now": now,
            "m12_now": {CN[s]: round(float(m12[s].iloc[NOW] * 100), 2) for s in sty}, "m1_now": {CN[s]: round(float(m1[s].iloc[NOW] * 100), 2) for s in sty}}


S5 = [s for s in STY if s != "big"]
E6, E5 = evaluate(STY, "六风格"), evaluate(S5, "五风格")
TAB = pd.concat([E6["tab"], E5["tab"]], ignore_index=True)
TAB.round(3).to_csv(OUT / "rotation_table.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
print(TAB[["风格范围", "规则", "年化超额%", "信息比率", "超额最大回撤%", "对等权%", "对等权t", "对静态%", "对静态t", "2011–2017对等权%", "2018–2026对等权%", "2011–2017对静态%", "2018–2026对静态%", "月均换手%", "成立"]].round(2).to_string(index=False))
print(TAB[["风格范围", "规则", "2026年对等权%"] + [c for c in TAB.columns if c.startswith("新数据")]].round(2).to_string(index=False))
summ = {"样本": {"六风格": [str(sig[E6["start"]].date()), str(sig[TR - 1].date()), TR - E6["start"]], "五风格": [str(sig[E5["start"]].date()), str(sig[TR - 1].date()), TR - E5["start"]]},
        "成立的规则(六风格)": [r for r, o in zip(E6["tab"]["规则"], E6["tab"]["成立"]) if o], "平均持有比例(六风格)": E6["hold_avg"],
        "10月末信号会持有(六风格)": E6["now"], "10月末信号会持有(五风格)": E5["now"], "10月末过去12个月超额%": E6["m12_now"], "10月当月超额%": E6["m1_now"],
        "表": TAB.round(3).to_dict("records")}
(OUT / "r36_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: summ[k] for k in ("样本", "成立的规则(六风格)", "10月末信号会持有(六风格)", "10月末过去12个月超额%")}, ensure_ascii=False, indent=1))

# ── 图 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
SHOW = {"过去 12 个月最强 2 个": "#1baf7a", "名次合成 · 持有 2 个": "#eb6834", "名次合成 · 按名次倾斜": "#eda100", "过去 1 个月最强 2 个": "#2a78d6", "开关 · 12 个月最强 2 个或等权": "#8a5cd6"}
fig, axes = plt.subplots(4, 1, figsize=(13, 18), gridspec_kw={"height_ratios": [1.5, 2.2, 1.6, 1.3]}, sharex=True)


def rel(a: pd.Series, b: pd.Series) -> np.ndarray:
    return np.exp((np.log1p(a) - np.log1p(b)).cumsum().values)


ax = axes[0]; b0 = bench_all.iloc[E6["start"]:TR]; xd = C.exit[E6["start"]:TR]
for E, tag, c in ((E6, "六风格等权", "#d1495b"), (E5, "五风格等权", "#9aa3ad")):
    r = E["tab"].set_index("规则").loc["等权"]
    ax.plot(xd, rel(E["res"]["等权"]["net"], b0), color=c, lw=2.2, label=f"{tag}  年化超额 {r['年化超额%']:.1f}%, 信息比率 {r['信息比率']:.2f}, 超额最大回撤 {r['超额最大回撤%']:.1f}%")
ax.axhline(1, color="#9aa3ad", lw=0.8); ax.set_yscale("log"); ax.grid(alpha=0.25); ax.legend(fontsize=9.5, frameon=False, loc="upper left")
ax.set_title("底仓: 风格等权相对中证全指全收益的净值 (扣费后; 对数坐标)", loc="left", fontsize=12)
for ax, E, tag in ((axes[1], E6, "六风格"), (axes[2], E5, "五风格")):
    xd = C.exit[E["start"]:TR]; ewn = E["res"]["等权"]["net"]
    for nm, c in SHOW.items():
        r = E["tab"].set_index("规则").loc[nm]
        ax.plot(xd, rel(E["res"][nm]["net"], ewn), color=c, lw=2.2 if nm.startswith("过去 12") else 1.3, label=f"{nm}  对等权 {r['对等权%']:+.1f}% (t {r['对等权t']:.2f}), 对静态 {r['对静态%']:+.1f}% (t {r['对静态t']:.2f})")
    ax.axhline(1, color="#9aa3ad", lw=0.8); ax.axvspan(C.exit[int(np.searchsorted(sig.values, np.datetime64(NEW0)))], xd[-1], color="#f2d6d6", alpha=0.5, lw=0)
    ax.set_yscale("log"); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left")
    ax.set_title(f"{tag}: 各轮动规则相对{tag}等权的净值 (扣费后; 对数坐标; 红底 = 研究之后的新数据)", loc="left", fontsize=12)
ax = axes[3]; A = E6["rules"]["过去 12 个月最强 2 个"][E6["start"]:TR]; xd = C.exit[E6["start"]:TR]
ax.stackplot(xd, A.T, labels=[CN[s] for s in STY], colors=[COL[s] for s in STY], alpha=0.9, step="post")
ax.set_ylim(0, 1); ax.legend(ncol=6, fontsize=9, frameon=False, loc="upper left", bbox_to_anchor=(0, -0.08)); ax.set_title("六风格「过去 12 个月最强 2 个」每期持有的风格", loc="left", fontsize=12)
fig.suptitle(f"风格轮动重新检验 (信号 {sig[E6['start']].date()} 至 {sig[TR - 1].date()})", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(OUT / "rotation_six_style.png", dpi=100)
print("DONE")
