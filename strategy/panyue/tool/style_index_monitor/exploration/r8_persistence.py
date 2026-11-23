"""r8 (SPEC.4.17): 风格持续性研究 + 用户指定的简单择时 (连续偏强 2 个月 → 下月持有)。
输入: rounds/r7/results/style_index_ret_daily.csv (现行采用版) 与 等权 17 描述符版。"""
from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

PROJ = Path(__file__).resolve().parents[1]
SRC, OUT = PROJ / "rounds" / "r7" / "results", PROJ / "rounds" / "r8" / "results"
import os  # noqa: E402
if os.environ.get("STYLE_SRC"):                       # 在另一版四风格产物上重跑 (SPEC.4.30): 不覆盖本轮原结果
    SRC, OUT = Path(os.environ["STYLE_SRC"]), Path(os.environ["STYLE_OUT"])
OUT.mkdir(parents=True, exist_ok=True)
STY = os.environ.get("STYLE_LIST", "lvd,micro,valq,growth").split(",")        # 五风格: STYLE_LIST=lvd,micro,valq,growth,nation (SPEC.4.43)
CN = {"lvd": "低波红利", "micro": "高波低流", "valq": "价值", "growth": "成长", "nation": "国家"}
NS = {4: "四", 5: "五"}[len(STY)]
EW = f"{NS}风格等权"
COST = 0.0015


def load(name):
    d = pd.read_csv(SRC / name, index_col=0, parse_dates=True)
    cal = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1                        # 自然月收益 (定信号用)
    first = pd.Series(d.index, index=d.index).groupby([d.index.year, d.index.month]).first().values
    grp = np.searchsorted(first, d.index, side="left")                              # 月初首个交易日收盘 → 下月初首个交易日收盘
    hold = (1 + d).groupby(grp).prod() - 1
    hold.index = [pd.Timestamp(first[min(i, len(first) - 1)]) for i in hold.index]  # 以「卖出日」所在月的月初标记
    return d, cal, hold


d, cal, hold = load("style_index_ret_daily.csv")
HAS0 = (SRC / "style_index_ret_daily_equal17.csv").exists()        # 等权 17 描述符的对照版只有四风格有
if HAS0:
    d0, cal0, hold0 = load("style_index_ret_daily_equal17.csv")
ex = cal[STY].sub(cal["bench"], axis=0)
months = cal.index
# 持有期: 信号月 t (自然月末) → 买入 = t+1 月首个交易日收盘, 卖出 = t+2 月首个交易日收盘
first_day = pd.Series(d.index, index=d.index).groupby([d.index.year, d.index.month]).first()
fd = pd.DatetimeIndex(first_day.values)


def hold_ret(t):
    """信号月 t 之后的持有期收益 (各风格与基准)。"""
    buy = fd[fd > t]
    if len(buy) < 2:
        return None
    seg = d.loc[(d.index > buy[0]) & (d.index <= buy[1])]
    return (1 + seg).prod() - 1


H = pd.DataFrame({t: hold_ret(t) for t in months if hold_ret(t) is not None}).T      # index = 信号月
HX = H[STY].sub(H["bench"], axis=0)


def strategy(exc: pd.DataFrame, Hh: pd.DataFrame, k: int = 2, mode: str = "beat", fallback: str = "bench") -> tuple[pd.Series, pd.DataFrame]:
    if mode == "beat":
        strong = exc > 0
    else:
        strong = exc.eq(exc.max(axis=1), axis=0)
    sig = strong.rolling(k).sum() == k
    W = pd.DataFrame(0.0, index=Hh.index, columns=STY + ["bench"])
    for t in Hh.index:
        pick = [s for s in STY if t in sig.index and bool(sig.at[t, s])]
        if pick:
            W.loc[t, pick] = 1.0 / len(pick)
        elif fallback == "bench":
            W.at[t, "bench"] = 1.0
        else:
            W.loc[t, STY] = 1.0 / len(STY)
    return (W * Hh[STY + ["bench"]]).sum(axis=1), W


def perf(r: pd.Series, b: pd.Series) -> dict:
    r, b = r.dropna(), b.reindex(r.dropna().index)
    nav, yrs = (1 + r).cumprod(), len(r) / 12
    x = np.log1p(r) - np.log1p(b)
    xn = np.exp(x.cumsum())
    return {"年化收益%": round(float(nav.iloc[-1] ** (1 / yrs) - 1) * 100, 1), "年化波动%": round(float(r.std() * np.sqrt(12)) * 100, 1),
            "最大回撤%": round(float((nav / nav.cummax() - 1).min()) * 100, 1), "年化超额%": round(float(x.mean() * 1200), 1),
            "超额最大回撤%": round(float((xn / xn.cummax() - 1).min()) * 100, 1), "超额月胜率%": round(float((x > 0).mean()) * 100, 0),
            "超额t": round(float(x.mean() / x.std() * np.sqrt(len(x))), 2), "月数": int(len(r))}


res = {"sample": [str(H.index[0].date()), str(H.index[-1].date()), int(len(H))]}
# ════════ A. 用户指定的简单择时 ════════
main, Wm = strategy(ex, H)
turn = (Wm.diff().abs().sum(axis=1) / 2).fillna(0)
main_net = main - turn.shift(0) * 2 * COST
navs = pd.DataFrame({"简单择时": main, "简单择时(扣换仓费)": main_net, EW: H[STY].mean(axis=1), "中证全指全收益": H["bench"], **{CN[s]: H[s] for s in STY}})
navs.index = [fd[fd > t][1] for t in navs.index]                                    # 以卖出日标记
(1 + navs).cumprod().to_csv(OUT / "simple_timing_nav.csv", encoding="utf-8")
A = {"简单择时 (连续 2 个月跑赢基准)": perf(main, H["bench"]), "同上, 扣换仓费": perf(main_net, H["bench"]), EW + "长期持有": perf(H[STY].mean(axis=1), H["bench"]),
     "中证全指全收益": perf(H["bench"], H["bench"]), **{f"长期持有 {CN[s]}": perf(H[s], H["bench"]) for s in STY}}
for seg, (a, b) in {"2010-2017": ("2010", "2017"), "2018-2026": ("2018", "2026"), "2013起(权重样本外)": ("2013", "2026")}.items():
    A[f"简单择时 {seg}"] = perf(main.loc[a:b], H["bench"].loc[a:b])
    A[f"{EW} {seg}"] = perf(H[STY].mean(axis=1).loc[a:b], H["bench"].loc[a:b])
hold_share = {CN[s]: round(float((Wm[s] > 0).mean()), 2) for s in STY}
hold_share["基准(无风格满足)"] = round(float((Wm["bench"] > 0).mean()), 2)
res["A_简单择时"] = {"表现": A, "各风格被持有的月份占比": hold_share, "平均每月持有风格数": round(float((Wm[STY] > 0).sum(axis=1).mean()), 2),
                  "月均换手(单边)": round(float(turn.mean()), 2)}
var = {}
for k in (1, 2, 3):
    for mode in ("beat", "top"):
        for fb in ("bench", "ew"):
            r, _ = strategy(ex, H, k, mode, fb)
            var[f"连续{k}月|{'跑赢基准' if mode == 'beat' else '当月最强'}|无信号持{'基准' if fb == 'bench' else EW}"] = perf(r, H["bench"])
if HAS0:
    ex0 = cal0[STY].sub(cal0["bench"], axis=0)
    H0 = pd.DataFrame({t: ((1 + d0.loc[(d0.index > fd[fd > t][0]) & (d0.index <= fd[fd > t][1])]).prod() - 1) for t in H.index}).T
    var["等权17描述符版指数|连续2月|跑赢基准|无信号持基准"] = perf(strategy(ex0, H0)[0], H0["bench"])
res["A_对照组"] = var
pd.DataFrame(var).T.to_csv(OUT / "simple_timing_variants.csv", encoding="utf-8")
# 每个风格单独看: 信号成立的月份 vs 不成立的月份, 次月超额
sig2 = (ex > 0).rolling(2).sum() == 2
per = {}
for s in STY:
    x = HX[s]; on = sig2[s].reindex(x.index).fillna(False)
    a_, b_ = x[on], x[~on]
    per[CN[s]] = {"信号月数": int(on.sum()), "信号后次月超额均值%": round(float(a_.mean() * 100), 2), "信号后次月跑赢比例": round(float((a_ > 0).mean()), 2),
                  "无信号时次月超额均值%": round(float(b_.mean() * 100), 2), "无信号时跑赢比例": round(float((b_ > 0).mean()), 2),
                  "差异t": round(float((a_.mean() - b_.mean()) / np.sqrt(a_.var() / len(a_) + b_.var() / len(b_))), 2)}
res["A_逐风格"] = per

# ════════ B. 持续性结构 ════════
lx = np.log1p(cal[STY]).sub(np.log1p(cal["bench"]), axis=0)                          # 自然月对数超额
nx = lx.shift(-1)                                                                    # 下个自然月
cond = {}
for s in STY:
    up = (lx[s] > 0).astype(int)
    run_up = up.groupby((up != up.shift()).cumsum()).cumsum() * up
    dn = 1 - up
    run_dn = dn.groupby((dn != dn.shift()).cumsum()).cumsum() * dn
    row = {"无条件": {"n": int(nx[s].notna().sum()), "下月跑赢比例": round(float((nx[s] > 0).mean()), 2), "下月超额%": round(float(nx[s].mean() * 100), 2)}}
    for k in range(1, 7):
        m = (run_up >= k) & nx[s].notna()
        row[f"已连续跑赢≥{k}月"] = {"n": int(m.sum()), "下月跑赢比例": round(float((nx[s][m] > 0).mean()), 2), "下月超额%": round(float(nx[s][m].mean() * 100), 2)}
    for k in range(1, 5):
        m = (run_dn >= k) & nx[s].notna()
        row[f"已连续跑输≥{k}月"] = {"n": int(m.sum()), "下月跑赢比例": round(float((nx[s][m] > 0).mean()), 2), "下月超额%": round(float(nx[s][m].mean() * 100), 2)}
    cond[CN[s]] = row
res["B_条件概率"] = cond
res["B_自相关"] = {CN[s]: {f"滞后{k}": round(float(lx[s].autocorr(k)), 2) for k in range(1, 13)} for s in STY}
res["B_自相关_2倍标准误"] = round(2 / np.sqrt(len(lx)), 2)
K = [1, 2, 3, 6, 12, 24, 36]
ts, xs = {}, {}
for s in STY:
    ts[CN[s]] = {}
    for k in K:
        x = lx[s].rolling(k).sum()
        dd = pd.concat([nx[s].rename("y"), x.rename("x")], axis=1).dropna()
        r = dd.x.corr(dd.y)
        halves = [dd.loc[:"2017"].x.corr(dd.loc[:"2017"].y), dd.loc["2018":].x.corr(dd.loc["2018":].y)]
        ts[CN[s]][f"{k}月"] = {"相关": round(float(r), 2), "t": round(float(r * np.sqrt((len(dd) - 2) / (1 - r * r))), 2), "前半": round(float(halves[0]), 2), "后半": round(float(halves[1]), 2)}
for k in K:
    past = lx.rolling(k).sum().dropna()
    y = nx.reindex(past.index).dropna()
    past = past.reindex(y.index)
    win = pd.Series([y.at[t, past.loc[t].idxmax()] for t in y.index], index=y.index)
    lose = pd.Series([y.at[t, past.loc[t].idxmin()] for t in y.index], index=y.index)
    df_ = win - lose
    xs[f"{k}月"] = {"持有最强_年化超额%": round(float(win.mean() * 1200), 1), "持有最弱_年化超额%": round(float(lose.mean() * 1200), 1), "强减弱_年化%": round(float(df_.mean() * 1200), 1),
                   "强减弱_t": round(float(df_.mean() / df_.std() * np.sqrt(len(df_))), 2), "强减弱_前半%": round(float(df_.loc[:"2017"].mean() * 1200), 1),
                   "强减弱_后半%": round(float(df_.loc["2018":].mean() * 1200), 1), "最强风格每月更替概率": round(float((past.idxmax(axis=1) != past.idxmax(axis=1).shift()).mean()), 2)}
res["B_自身动量"], res["B_截面动量"] = ts, xs
r12 = lx.rolling(12).sum().dropna()
dur = {}
for s in STY:
    sg = np.sign(r12[s]); runs = sg.groupby((sg != sg.shift()).cumsum())
    L_ = runs.size(); sgn = runs.first()
    dur[CN[s]] = {"占优段平均月数": round(float(L_[sgn > 0].mean()), 1), "占优段中位": float(L_[sgn > 0].median()), "落后段平均月数": round(float(L_[sgn < 0].mean()), 1),
                  "最长占优": int(L_[sgn > 0].max()), "最长落后": int(L_[sgn < 0].max()), "切换次数": int(len(L_) - 1), "占优月份占比": round(float((sg > 0).mean()), 2)}
lead = r12.idxmax(axis=1)
res["B_状态时长"] = dur
res["B_领先风格"] = {"平均持续月数": round(float(lead.groupby((lead != lead.shift()).cumsum()).size().mean()), 1), "领先月份占比": lead.map(CN).value_counts(normalize=True).round(2).to_dict()}
pairs = {}
for a_, b_ in combinations(STY, 2):
    rel = lx[a_] - lx[b_]
    z = rel.rolling(36).sum()
    pct = z.expanding(min_periods=60).rank(pct=True)
    fwd = rel.rolling(12).sum().shift(-12)
    dd = pd.concat([pct.rename("p"), fwd.rename("f"), z.rename("z")], axis=1).dropna()
    hi, lo = dd[dd.p >= 0.9].f, dd[dd.p <= 0.1].f
    pairs[f"{CN[a_]}−{CN[b_]}"] = {"三年相对强弱与后一年的相关": round(float(dd.z.corr(dd.f)), 2), "极强后一年%": None if hi.empty else round(float(hi.mean() * 100), 1), "极强月数": int(len(hi)),
                                  "极弱后一年%": None if lo.empty else round(float(lo.mean() * 100), 1), "极弱月数": int(len(lo)), "其余后一年%": round(float(dd[(dd.p > 0.1) & (dd.p < 0.9)].f.mean() * 100), 1),
                                  "不重叠样本的相关(每12月取一)": round(float(dd.iloc[::12].z.corr(dd.iloc[::12].f)), 2), "不重叠样本数": int(len(dd.iloc[::12]))}
res["B_长周期回归"] = pairs
(OUT / "r8_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

# ════════ 图 ════════
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
NAV = (1 + navs).cumprod()
NAV = pd.concat([pd.DataFrame(1.0, index=[fd[fd > H.index[0]][0]], columns=NAV.columns), NAV])
COL = {"低波红利": "#2a78d6", "高波低流": "#eb6834", "价值": "#1baf7a", "成长": "#eda100", "国家": "#8a5cd6"}
fig, axes = plt.subplots(3, 1, figsize=(11, 11.5), gridspec_kw={"height_ratios": [3.2, 1.6, 0.9]}, sharex=True)
ax = axes[0]
for s in [CN[k] for k in STY]:
    ax.plot(NAV.index, NAV[s], color=COL[s], lw=1.1, alpha=0.75, label=f"长期持有 {s}")
ax.plot(NAV.index, NAV[EW], color="#7a838d", lw=1.4, ls="--", label=EW)
ax.plot(NAV.index, NAV["中证全指全收益"], color="#b9bec4", lw=1.6, label="中证全指全收益")
ax.plot(NAV.index, NAV["简单择时(扣换仓费)"], color="#14181d", lw=1.2, ls=":", label="简单择时 (扣换仓费)")
ax.plot(NAV.index, NAV["简单择时"], color="#14181d", lw=2.4, label="简单择时: 连续 2 个月跑赢基准 → 下月持有")
ax.set_yscale("log"); ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}")); ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))
ax.set_yticks([0.5, 1, 2, 4, 8, 16, 32]); ax.grid(alpha=0.25); ax.legend(loc="upper left", fontsize=9, ncol=2, frameon=False)
ax.set_title(NS + "风格简单择时的净值 (2010-01 = 1, 对数坐标; 纸面组合, 月末定、次月首个交易日收盘换仓)", fontsize=12, loc="left")
ax2 = axes[1]
for nm, c, lw in (("简单择时", "#14181d", 2.2), ("简单择时(扣换仓费)", "#14181d", 1.0), (EW, "#7a838d", 1.4)):
    ax2.plot(NAV.index, NAV[nm] / NAV["中证全指全收益"], color=c, lw=lw, ls=":" if "扣" in nm else ("--" if nm == EW else "-"), label=nm + " ÷ 基准")
ax2.axhline(1, color="#b9bec4", lw=0.8); ax2.set_yscale("log"); ax2.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}")); ax2.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))
ax2.set_yticks([1, 2, 4, 8]); ax2.grid(alpha=0.25); ax2.legend(loc="upper left", fontsize=9, frameon=False); ax2.set_title("相对基准的净值", fontsize=11, loc="left")
ax3 = axes[2]
Wp = Wm.copy(); Wp.index = [fd[fd > t][0] for t in Wp.index]
bot = np.zeros(len(Wp))
for s in STY:
    ax3.bar(Wp.index, Wp[s], bottom=bot, width=25, color=COL[CN[s]], label=CN[s]); bot += Wp[s].values
ax3.bar(Wp.index, Wp["bench"], bottom=bot, width=25, color="#dfe3e7", label="基准 (无风格满足)")
ax3.set_ylim(0, 1); ax3.set_yticks([0, 0.5, 1]); ax3.legend(loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=5, fontsize=9, frameon=False); ax3.set_title("每月持有的风格", fontsize=11, loc="left")
fig.tight_layout()
fig.savefig(OUT / "simple_timing_nav.png", dpi=140)

pd.set_option("display.width", 250)
print("样本:", res["sample"])
print("\n[A] 简单择时\n" + pd.DataFrame(A).T.to_string())
print("\n各风格被持有的月份占比:", hold_share, "| 平均持有风格数", res["A_简单择时"]["平均每月持有风格数"], "| 月均换手", res["A_简单择时"]["月均换手(单边)"])
print("\n逐风格: 信号成立 vs 不成立\n" + pd.DataFrame(per).T.to_string())
print("\n对照组\n" + pd.DataFrame(var).T[["年化收益%", "最大回撤%", "年化超额%", "超额最大回撤%", "超额月胜率%", "超额t"]].to_string())
print("\n[B] 条件概率 (下月跑赢比例 / 下月超额% / 样本数)")
for s, row in cond.items():
    print(" ", s, " | ".join(f"{k}: {v['下月跑赢比例']}/{v['下月超额%']}/{v['n']}" for k, v in row.items()))
print("\n自相关 (2 倍标准误 ±", res["B_自相关_2倍标准误"], ")\n" + pd.DataFrame(res["B_自相关"]).T.to_string())
print("\n自身动量 (相关 / t)")
for s, row in ts.items():
    print(" ", s, " | ".join(f"{k}: {v['相关']}/{v['t']}" for k, v in row.items()))
print("\n截面动量\n" + pd.DataFrame(xs).T.to_string())
print("\n状态时长\n" + pd.DataFrame(dur).T.to_string()); print("领先风格:", res["B_领先风格"])
print("\n长周期回归\n" + pd.DataFrame(pairs).T.to_string())
