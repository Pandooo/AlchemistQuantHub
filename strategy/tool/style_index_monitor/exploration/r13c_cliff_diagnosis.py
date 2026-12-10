"""r13 之三 (SPEC.4.35): 2024 年之后五风格对宽基的解释力断崖, 在 Barra 里是被哪个风格解释的。描述性诊断。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402

OUT, K0 = N.R13, 36
BCN = {"size": "规模", "beta": "Beta", "momentum": "动量", "residual_volatility": "残差波动", "non_linear_size": "非线性规模", "book_to_price": "账面市值比", "liquidity": "流动性",
       "earnings_yield": "盈利收益率", "growth": "成长(Barra)", "leverage": "杠杆"}
P = L.build_cache()
S5, _ = N.five_style(P)
FIVE = list(L.STYLES)
sig, days, T = P["sig"], P["days"], len(P["sig"])
U, MV = P["univ"].values, P["mv"].values.astype(float)
S = {s: S5[s].values.astype(float) for s in FIVE}
B = {k: P["B"][k].values.astype(float) for k in L.BARRA}
OK = U & ~np.isnan(MV) & np.all([~np.isnan(v) for v in B.values()], axis=0) & np.all([~np.isnan(v) for v in S.values()], axis=0)
ser = pd.Series(days, index=days)
wk = pd.DatetimeIndex(ser.groupby(pd.Grouper(freq="W-FRI")).last().dropna().values)
PX = P["px"].reindex(wk).values.astype(float)
sig_pos = np.searchsorted(sig.values, wk.values, side="right") - 1
WEEKS = [(i, sig_pos[i - 1]) for i in range(1, len(wk)) if sig_pos[i - 1] >= K0 and wk[i] <= P["exit"][-1]]
wk_idx = pd.DatetimeIndex([wk[i] for i, _ in WEEKS])
YW = {i: PX[i] / PX[i - 1] - 1 for i, _ in WEEKS}


def factor_returns(expos):
    out = []
    for i, k in WEEKS:
        y = YW[i]; ok = OK[k] & ~np.isnan(y)
        w = np.sqrt(np.sqrt(MV[k][ok])); X = np.hstack([np.ones((int(ok.sum()), 1)), np.column_stack([e[k][ok] for e in expos])])
        b, *_ = np.linalg.lstsq(X * w[:, None], y[ok] * w, rcond=None)
        out.append(b[1:])
    return np.array(out)


idx_w = P["idx_px"].reindex(wk).pct_change().reindex(wk_idx)
ref = idx_w["000985.XSHG"]
BROAD = [c for c in L.BROAD if c in idx_w.columns]
Y = {c: (idx_w[c] - ref).values for c in BROAD}
pre, post = np.asarray(wk_idx < "2024-01-01"), np.asarray(wk_idx >= "2024-01-01")


def r2(y, X, m):
    mm = m & ~np.isnan(y)
    Xm = np.hstack([np.ones((int(mm.sum()), 1)), X[mm]]); b, *_ = np.linalg.lstsq(Xm, y[mm], rcond=None)
    return 1 - (y[mm] - Xm @ b).var() / y[mm].var()


def score(FRx):
    r = {}
    for tag, m in (("2013–2023", pre), ("2024 之后", post)):
        v = {L.BROAD[c]: r2(Y[c], FRx, m) for c in BROAD}
        r[tag] = {"中位": float(np.median(list(v.values()))), **v}
    return r


F5 = factor_returns([S[s] for s in FIVE])
F10 = factor_returns([B[k] for k in L.BARRA])
base, full10 = score(F5), score(F10)
rows = []
for k in L.BARRA:
    add = score(factor_returns([S[s] for s in FIVE] + [B[k]]))
    drop = score(factor_returns([B[j] for j in L.BARRA if j != k]))
    rows.append({"Barra风格": BCN[k], "加入五风格后: 2013–2023": add["2013–2023"]["中位"], "加入五风格后: 2024 之后": add["2024 之后"]["中位"],
                 "2024 之后的提高": add["2024 之后"]["中位"] - base["2024 之后"]["中位"], "2013–2023 的提高": add["2013–2023"]["中位"] - base["2013–2023"]["中位"],
                 "从十个里去掉后: 2024 之后": drop["2024 之后"]["中位"], "去掉后的损失": full10["2024 之后"]["中位"] - drop["2024 之后"]["中位"],
                 **{f"2024后·{n}": add["2024 之后"][n] - base["2024 之后"][n] for n in L.BROAD.values() if n in add["2024 之后"]}})
    print(f"[add] {BCN[k]}: 2024 之后 {base['2024 之后']['中位']:.3f} → {add['2024 之后']['中位']:.3f}", flush=True)
TAB = pd.DataFrame(rows).sort_values("2024 之后的提高", ascending=False)
TAB.round(4).to_csv(OUT / "cliff_add_one.csv", index=False, encoding="utf-8")
top = [k for k in L.BARRA if BCN[k] in list(TAB["Barra风格"].head(2))]
top = sorted(top, key=lambda k: -float(TAB.set_index("Barra风格").at[BCN[k], "2024 之后的提高"]))
F6 = factor_returns([S[s] for s in FIVE] + [B[top[0]]])
F7 = factor_returns([S[s] for s in FIVE] + [B[top[0]], B[top[1]]])
s6, s7 = score(F6), score(F7)
# 滚动三年
WIN, STEP = 156, 4
ends = list(range(WIN, len(wk_idx) + 1, STEP))
allm = np.ones(len(wk_idx), dtype=bool)


def rolling(FRx):
    out = []
    for e in ends:
        m = np.zeros(len(wk_idx), dtype=bool); m[e - WIN:e] = True
        out.append(np.median([r2(Y[c], FRx, m) for c in BROAD]))
    return pd.Series(out, index=wk_idx[[e - 1 for e in ends]])


ROLL = pd.DataFrame({"五风格": rolling(F5), f"五风格 + {BCN[top[0]]}": rolling(F6), f"五风格 + {BCN[top[0]]} + {BCN[top[1]]}": rolling(F7), "Barra 全部十个": rolling(F10)})
ROLL.round(4).to_csv(OUT / "cliff_rolling.csv", encoding="utf-8")
# 事件周
ev = np.asarray((wk_idx >= "2024-01-22") & (wk_idx <= "2024-02-29"))
FB = pd.DataFrame(F10, index=wk_idx, columns=[BCN[k] for k in L.BARRA]); FS = pd.DataFrame(F5, index=wk_idx, columns=[L.CN[s] for s in FIVE])
zB = ((FB - FB[~ev].mean()) / FB[~ev].std())[ev]; zS = ((FS - FS[~ev].mean()) / FS[~ev].std())[ev]
fit_rows = []
for c in BROAD:
    m = ~np.isnan(Y[c])
    for nm, FRx in (("五风格", F5), (f"五风格 + {BCN[top[0]]}", F6), ("Barra 全部十个", F10)):
        Xm = np.hstack([np.ones((int((m & ~ev).sum()), 1)), FRx[m & ~ev]]); b, *_ = np.linalg.lstsq(Xm, Y[c][m & ~ev], rcond=None)      # 系数用事件之外的周估计
        fit = np.hstack([np.ones((int(ev.sum()), 1)), FRx[ev]]) @ b
        for d, a_, f_ in zip(wk_idx[ev], Y[c][ev], fit):
            fit_rows.append({"指数": L.BROAD[c], "周": str(d.date()), "模型": nm, "实际超额%": a_ * 100, "拟合%": f_ * 100, "残差%": (a_ - f_) * 100})
FIT = pd.DataFrame(fit_rows)
FIT.round(3).to_csv(OUT / "cliff_event_weeks.csv", index=False, encoding="utf-8")
resid_abs = FIT.groupby("模型")["残差%"].apply(lambda s: float(s.abs().mean()))
# 2024 之后剔除事件周; 以及全样本里该风格周收益最极端的几周
post_ex = post & ~ev
ex_tab = {nm: float(np.median([r2(Y[c], FRx, post_ex) for c in BROAD])) for nm, FRx in (("五风格", F5), (f"五风格 + {BCN[top[0]]}", F6), ("Barra 全部十个", F10))}
zall = (FB[BCN[top[0]]] - FB[BCN[top[0]]].mean()) / FB[BCN[top[0]]].std()
extreme = {str(k.date()): round(float(v), 1) for k, v in zall.reindex(zall.abs().sort_values(ascending=False).index[:8]).items()}
post_ex2 = post & ~np.isin(np.arange(len(wk_idx)), np.argsort(-zall.abs().values)[:8])
ex_tab2 = {nm: float(np.median([r2(Y[c], FRx, post_ex2) for c in BROAD])) for nm, FRx in (("五风格", F5), (f"五风格 + {BCN[top[0]]}", F6), ("Barra 全部十个", F10))}

# 非线性规模与五风格的关系: 截面上能否被五风格 (及规模) 复述
k0 = top[0]; rep = []
for t in range(K0, T, 3):
    ok = OK[t]; y = B[k0][t][ok]
    X = np.hstack([np.ones((int(ok.sum()), 1)), np.column_stack([S[s][t][ok] for s in FIVE])]); b, *_ = np.linalg.lstsq(X, y, rcond=None)
    rep.append(1 - ((y - X @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum())
corr5 = {L.CN[s]: float(np.mean([np.corrcoef(B[k0][t][OK[t]], S[s][t][OK[t]])[0, 1] for t in range(K0, T, 3)])) for s in FIVE}

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 2, figsize=(15.5, 10))
ax = axes[0, 0]
d = TAB.sort_values("2024 之后的提高")
ax.barh(d["Barra风格"], d["2024 之后的提高"], color=["#eb6834" if v == d["2024 之后的提高"].max() else "#7a838d" for v in d["2024 之后的提高"]], edgecolor="white", label="2024 之后")
ax.barh(d["Barra风格"], d["2013–2023 的提高"], height=0.35, color="#b9bec4", edgecolor="white", label="2013–2023 (对照)")
for yv, v in enumerate(d["2024 之后的提高"]):
    ax.text(v + 0.004, yv, f"{v:+.3f}", va="center", fontsize=8.5)
ax.axvline(0, color="#7a838d", lw=0.8); ax.grid(alpha=0.25, axis="x"); ax.legend(fontsize=9, frameon=False, loc="lower right")
ax.set_title(f"在五风格之上加一个 Barra 风格, 宽基解释比例提高多少 (五风格: 2024 之后 {base['2024 之后']['中位']:.2f}, 此前 {base['2013–2023']['中位']:.2f})", fontsize=10.5, loc="left")
ax = axes[0, 1]
for (nm, c, lw, ls) in zip(ROLL.columns, ["#14181d", "#eb6834", "#2a78d6", "#b9bec4"], [2.4, 2.0, 1.5, 1.4], ["-", "-", "-", "--"]):
    ax.plot(ROLL.index, ROLL[nm], color=c, lw=lw, ls=ls, label=nm)
ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="lower left"); ax.set_title("宽基指数周超额被解释的比例 (5 个取中位, 滚动三年)", fontsize=11, loc="left")
ax = axes[1, 0]
zz = pd.concat([zS, zB], axis=1)
im = ax.imshow(zz.T.values, aspect="auto", cmap="RdBu_r", vmin=-8, vmax=8)
ax.set_yticks(range(zz.shape[1])); ax.set_yticklabels(zz.columns, fontsize=8.5); ax.set_xticks(range(zz.shape[0])); ax.set_xticklabels([d_.strftime("%m-%d") for d_ in zz.index], fontsize=8.5)
for i in range(zz.shape[0]):
    for j in range(zz.shape[1]):
        ax.text(i, j, f"{zz.values[i, j]:+.1f}", ha="center", va="center", fontsize=7.5, color="white" if abs(zz.values[i, j]) > 5 else "#14181d")
ax.axhline(len(FIVE) - 0.5, color="#14181d", lw=1)
ax.set_title("2024 年 1 月下旬至 2 月: 各风格当周收益偏离自身历史多少个标准差 (上: 五风格; 下: Barra)", fontsize=10.5, loc="left")
ax = axes[1, 1]
sub = FIT[FIT["指数"].isin(["中证2000", "中证1000", "中证500", "沪深300"])]
piv = sub.pivot_table(index=["指数", "周"], columns="模型", values="残差%").abs().groupby("指数").mean()
act = sub[sub["模型"] == "五风格"].assign(a=lambda x: x["实际超额%"].abs()).groupby("指数")["a"].mean()
order = ["中证2000", "中证1000", "中证500", "沪深300"]; x = np.arange(len(order))
ax.bar(x - 0.3, act.reindex(order), width=0.19, color="#b9bec4", edgecolor="white", label="实际周超额的平均幅度")
for i, (nm, c) in enumerate(zip(piv.columns, ["#2a78d6", "#14181d", "#eb6834"])):
    ax.bar(x - 0.1 + i * 0.2, piv[nm].reindex(order), width=0.19, color=c, edgecolor="white", label=f"没解释掉的部分: {nm}")
ax.set_xticks(x); ax.set_xticklabels(order); ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=8.5, frameon=False); ax.set_ylabel("百分点 / 周", fontsize=9)
ax.set_title("那六周里各指数相对中证全指的周超额: 实际幅度与各模型没解释掉的部分", fontsize=10.5, loc="left")
fig.suptitle("2024 年之后五风格解释力的断崖: Barra 里是谁解释的", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "cliff_diagnosis.png", dpi=125)
summ = {"base_five": base, "barra10": full10, "add_one": TAB.to_dict("records"), "top": [BCN[k] for k in top], "five_plus_top1": s6, "five_plus_top2": s7,
        "event_z_barra": zB.round(2).to_dict("index") if False else {str(k.date()): v for k, v in zB.round(2).to_dict("index").items()}, "event_z_five": {str(k.date()): v for k, v in zS.round(2).to_dict("index").items()},
        "event_resid_abs_mean": resid_abs.round(3).to_dict(), "post2024_ex_event": ex_tab, "extreme_weeks": extreme, "post2024_ex_extreme8": ex_tab2, f"{BCN[k0]}_replicated_by_five": float(np.mean(rep)), f"{BCN[k0]}_corr_with_five": corr5}
(OUT / "cliff_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 30)
print("五风格:", json.dumps(base, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print("Barra 十个:", json.dumps(full10, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print(TAB.round(3).to_string(index=False))
print("五风格 +", BCN[top[0]], ":", json.dumps(s6, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print("五风格 +", BCN[top[0]], "+", BCN[top[1]], ":", json.dumps(s7, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print("事件周 Barra 风格收益偏离(标准差):\n", zB.round(1).to_string()); print("事件周 五风格:\n", zS.round(1).to_string())
print("事件周平均残差(百分点):", resid_abs.round(2).to_dict())
print(BCN[k0], "被五风格复述的比例:", round(float(np.mean(rep)), 3), "| 与五风格得分的截面相关:", {k: round(v, 2) for k, v in corr5.items()})
print("滚动最新:", ROLL.iloc[-1].round(3).to_dict())
print("2024 之后剔除六个事件周:", {k: round(v, 3) for k, v in ex_tab.items()}); print("该风格周收益最极端的八周(标准差):", extreme); print("2024 之后剔除这八周里落在其中的:", {k: round(v, 3) for k, v in ex_tab2.items()})
print("DONE")
