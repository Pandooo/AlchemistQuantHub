"""r10 (SPEC.4.21): 四风格与 Barra 可对标风格的解释力对比。描述性对标, 不改现行采用版。
对照组 A 用户点名四个 / B 逐一匹配四个 / E 用 Barra 原料拼的四风格 / C 有对应关系的八个 / D 全部十个。"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

SRC, OUT = L.PROJ / "rounds" / "r7" / "results", L.PROJ / "rounds" / "r10" / "results"
import os  # noqa: E402
if os.environ.get("STYLE_SRC"):                       # 在另一版四风格产物上重跑 (SPEC.4.30): 不覆盖本轮原结果
    SRC, OUT = Path(os.environ["STYLE_SRC"]), Path(os.environ["STYLE_OUT"])
OUT.mkdir(parents=True, exist_ok=True)
K0, STY, CN = 36, L.STYLES, L.CN
BCN = {"size": "规模", "beta": "Beta", "momentum": "动量", "residual_volatility": "残差波动", "non_linear_size": "非线性规模",
       "book_to_price": "账面市值比", "liquidity": "流动性", "earnings_yield": "盈利收益率", "growth": "成长", "leverage": "杠杆"}
P = L.build_cache()
sig, cols, days, T = P["sig"], P["cols"], P["days"], len(P["sig"])
U, MV, RET = P["univ"].values, P["mv"].values.astype(float), P["ret"].values.astype(float)
S = {s: pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=sig, columns=cols).values.astype(float) for s in STY}
B = {k: P["B"][k].values.astype(float) for k in L.BARRA}
OK = U & ~np.isnan(MV) & np.all([~np.isnan(v) for v in B.values()], axis=0) & np.all([~np.isnan(v) for v in S.values()], axis=0)   # 各组共用的股票


# ── B 组: 评估窗口之前的 36 个月里做一对一匹配 ──
def xcorr(lo, hi):
    out = np.zeros((len(STY), len(L.BARRA)))
    for i, s in enumerate(STY):
        for j, k in enumerate(L.BARRA):
            out[i, j] = np.mean([np.corrcoef(S[s][t][OK[t]], B[k][t][OK[t]])[0, 1] for t in range(lo, hi)])
    return pd.DataFrame(out, index=[CN[s] for s in STY], columns=[BCN[k] for k in L.BARRA])


C_pre, C_oos = xcorr(0, K0), xcorr(K0, T)
ri, ci = linear_sum_assignment(-np.abs(C_pre.values))
MATCH = {STY[i]: (L.BARRA[j], float(np.sign(C_pre.values[i, j]))) for i, j in zip(ri, ci)}
C_pre.round(3).to_csv(OUT / "style_barra_corr_pre_window.csv", encoding="utf-8")
C_oos.round(3).to_csv(OUT / "style_barra_corr_oos.csv", encoding="utf-8")

# ── 各组的暴露 (label → 月末 × 股票) 与多头方向 ──
A_KEYS = ["growth", "book_to_price", "liquidity", "residual_volatility"]
A_DIR = {"growth": 1, "book_to_price": 1, "liquidity": -1, "residual_volatility": -1}
E_DEF = {"lvd": {"residual_volatility": -1, "beta": -1, "liquidity": -1, "earnings_yield": 1, "size": 1}, "micro": {"size": -1, "residual_volatility": 1},
         "valq": {"book_to_price": 1, "earnings_yield": 1}, "growth": {"growth": 1}}
E_X = {s: np.mean([sg * B[k] for k, sg in d.items()], axis=0) for s, d in E_DEF.items()}
SETS = {
    "四风格": {CN[s]: S[s] for s in STY},
    "A 用户点名四个": {BCN[k]: B[k] for k in A_KEYS},
    "B 逐一匹配四个": {f"{BCN[k]}(配{CN[s]})": B[k] for s, (k, _) in MATCH.items()},
    "E Barra原料拼四风格": {f"{CN[s]}(Barra原料)": E_X[s] for s in STY},
    "C 有对应的八个": {BCN[k]: B[k] for k in L.BARRA if k not in ("momentum", "non_linear_size")},
    "D 全部十个": {BCN[k]: B[k] for k in L.BARRA},
}
LONG = {   # 多头指数口径: 排序分 = 方向 × 暴露
    "四风格": {CN[s]: S[s] for s in STY},
    "A 用户点名四个": {BCN[k]: A_DIR[k] * B[k] for k in A_KEYS},
    "B 逐一匹配四个": {f"{BCN[k]}(配{CN[s]})": sg * B[k] for s, (k, sg) in MATCH.items()},
    "E Barra原料拼四风格": {f"{CN[s]}(Barra原料)": E_X[s] for s in STY},
}
REF = "四风格"
CMP = [k for k in SETS if k != REF]


def wls(y, X, w):
    sw_ = np.sqrt(w)
    b, *_ = np.linalg.lstsq(X * sw_[:, None], y * sw_, rcond=None)
    res = y - X @ b
    return b, 1 - np.sum(w * res ** 2) / np.sum(w * (y - np.average(y, weights=w)) ** 2)


def stack(d, t, ok):
    return np.column_stack([v[t][ok] for v in d.values()])


# ── 1–3 截面解释力 / 配对 / 互相的增量 ──
rows = []
for t in range(K0, T):
    ok = OK[t] & ~np.isnan(RET[t])
    n = int(ok.sum())
    y, w, one = RET[t][ok], np.sqrt(MV[t][ok]), np.ones((n, 1))
    X = {nm: stack(d, t, ok) for nm, d in SETS.items()}
    r = {"date": sig[t], "n": n}
    for nm in SETS:
        r[nm] = wls(y, np.hstack([one, X[nm]]), w)[1]
        r[f"adj|{nm}"] = 1 - (1 - r[nm]) * (n - 1) / (n - X[nm].shape[1] - 1)
    for nm in CMP:
        r[f"both|{nm}"] = wls(y, np.hstack([one, X[REF], X[nm]]), w)[1]
    rows.append(r)
XS = pd.DataFrame(rows).set_index("date")
XS.round(5).to_csv(OUT / "xs_r2_monthly.csv", encoding="utf-8")


def tstat(d):
    d = d.dropna()
    return float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d))))


xs_tab = []
for nm in SETS:
    row = {"组": nm, "风格个数": len(SETS[nm]), "截面解释比例(月均)": XS[nm].mean(), "调整后": XS[f"adj|{nm}"].mean(),
           "未解释比例的滚动36月变异系数": float(((1 - XS[nm]).rolling(36).mean().dropna()).std() / ((1 - XS[nm]).rolling(36).mean().dropna()).mean())}
    if nm != REF:
        d = XS[REF] - XS[nm]
        row.update({"四风格÷该组": XS[REF].mean() / XS[nm].mean(), "四风格减该组(月均)": d.mean(), "差值t": tstat(d), "四风格更高的月份占比": float((d > 0).mean()),
                    "调整后差值t": tstat(XS[f"adj|{REF}"] - XS[f"adj|{nm}"]),
                    "在该组之上加四风格的增量": float((XS[f"both|{nm}"] - XS[nm]).mean()), "在四风格之上加该组的增量": float((XS[f"both|{nm}"] - XS[REF]).mean())})
    xs_tab.append(row)
XS_TAB = pd.DataFrame(xs_tab)
XS_TAB.round(4).to_csv(OUT / "xs_r2_summary.csv", index=False, encoding="utf-8")
YR = XS[list(SETS)].groupby(XS.index.year).mean()
YR.round(4).to_csv(OUT / "xs_r2_by_year.csv", encoding="utf-8")

# ── 4 时序解释: 纯因子收益口径 (逐周截面回归; 暴露与权重取该周开始之前最近一个月末) ──
ser = pd.Series(days, index=days)
wk = pd.DatetimeIndex(ser.groupby(pd.Grouper(freq="W-FRI")).last().dropna().values)
PX = P["px"].reindex(wk).values.astype(float)
sig_pos = np.searchsorted(sig.values, wk.values, side="right") - 1      # 每个周末日: 不晚于它的最近一个信号月末
fr = {nm: [] for nm in SETS}
wk_idx = []
for i in range(1, len(wk)):
    k = sig_pos[i - 1]
    if k < K0 or wk[i] > P["exit"][-1]:
        continue
    y = PX[i] / PX[i - 1] - 1
    ok = OK[k] & ~np.isnan(y)
    yy, w, one = y[ok], np.sqrt(MV[k][ok]), np.ones((int(ok.sum()), 1))
    for nm, d in SETS.items():
        fr[nm].append(wls(yy, np.hstack([one, stack(d, k, ok)]), w)[0][1:])
    wk_idx.append(wk[i])
wk_idx = pd.DatetimeIndex(wk_idx)
FR = {nm: pd.DataFrame(np.array(v), index=wk_idx, columns=list(SETS[nm])) for nm, v in fr.items()}
FR[REF].round(6).to_csv(OUT / "factor_return_weekly_four_styles.csv", encoding="utf-8")
idx_w = P["idx_px"].reindex(wk).pct_change().reindex(wk_idx)
ref_w = idx_w["000985.XSHG"]
GROUPS = {"宽基": list(L.BROAD), "行业": [f"{c}.INDX" for c in P["sw_codes"]]}


def ts_fit(F):
    out = {}
    for g, codes in GROUPS.items():
        for c in codes:
            if c not in idx_w.columns:
                continue
            d = pd.concat([(idx_w[c] - ref_w).rename("y"), F], axis=1).dropna()
            if len(d) < 60:
                continue
            X = np.hstack([np.ones((len(d), 1)), d[F.columns].values])
            b, *_ = np.linalg.lstsq(X, d["y"].values, rcond=None)
            r2 = 1 - (d["y"].values - X @ b).var() / d["y"].var()
            out[(g, c)] = (r2, 1 - (1 - r2) * (len(d) - 1) / (len(d) - F.shape[1] - 1))
    return out


TSF = {nm: ts_fit(FR[nm]) for nm in SETS}
ts_tab, broad_detail = [], {}
for nm in SETS:
    row = {"组": nm, "风格个数": len(SETS[nm])}
    for g in GROUPS:
        v = np.array([x for (gg, _), x in TSF[nm].items() if gg == g])
        row[f"{g}(中位)"], row[f"{g}调整后(中位)"] = float(np.median(v[:, 0])), float(np.median(v[:, 1]))
        if nm != REF:
            a = np.array([TSF[REF][key][0] for key in TSF[nm] if key[0] == g]); b_ = np.array([x[0] for key, x in TSF[nm].items() if key[0] == g])
            row[f"{g}: 四风格更高的指数个数"] = f"{int((a > b_).sum())}/{len(a)}"
    ts_tab.append(row)
    broad_detail[nm] = {L.BROAD[c]: round(TSF[nm][("宽基", c)][0], 3) for c in L.BROAD if ("宽基", c) in TSF[nm]}
TS_TAB = pd.DataFrame(ts_tab)
TS_TAB.round(4).to_csv(OUT / "ts_r2_factor_return.csv", index=False, encoding="utf-8")
sw_names = {}
IND = pd.DataFrame({nm: {c: TSF[nm][("行业", c)][0] for (g, c) in TSF[nm] if g == "行业"} for nm in SETS})
IND.round(4).to_csv(OUT / "ts_r2_factor_return_by_industry.csv", encoding="utf-8")


# ── 5 时序解释: 多头指数口径 (与判据 ②③ 同一算法) ──
def slice_panel(k0):
    Q = dict(P)
    for key in ("sig", "entry", "exit"):
        Q[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Q


E = L.Engine(slice_panel(K0))


def long_index(arr):
    return E.index(E.picks(pd.DataFrame(np.where(OK, arr, np.nan), index=sig, columns=cols).iloc[K0:]))


def long_eval(idx: pd.DataFrame):
    ts = E.ts_r2(E._period(idx, "W-FRI").sub(E.ref_w, axis=0).dropna())
    pc = E._period(idx, "ME").sub(E.bench_m, axis=0).corr()
    return {"宽基(中位)": float(pd.Series(ts["broad"]).median()), "行业(中位)": float(pd.Series(ts["sw1"]).median()),
            "月超额两两相关最大绝对值": float(pc.where(~np.eye(len(pc), dtype=bool)).abs().max().max()),
            "宽基明细": {L.BROAD[k]: round(float(v), 3) for k, v in ts["broad"].items()}}


LONG_IDX = {nm: pd.DataFrame({lab: long_index(arr) for lab, arr in d.items()}) for nm, d in LONG.items()}
LG = {nm: long_eval(ix) for nm, ix in LONG_IDX.items()}
both_ends = {(k, sg): long_index(sg * B[k]) for k in A_KEYS for sg in (1, -1)}
combos = []
for sg in itertools.product((1, -1), repeat=4):
    ev = long_eval(pd.DataFrame({BCN[k]: both_ends[(k, s_)] for k, s_ in zip(A_KEYS, sg)}))
    combos.append({"方向": "/".join(f"{BCN[k]}{'高' if s_ > 0 else '低'}" for k, s_ in zip(A_KEYS, sg)), "宽基(中位)": ev["宽基(中位)"], "行业(中位)": ev["行业(中位)"]})
COMBO = pd.DataFrame(combos)
COMBO.round(4).to_csv(OUT / "ts_r2_long_only_setA_16_directions.csv", index=False, encoding="utf-8")
LG_TAB = pd.DataFrame([{"组": nm, **{k: v for k, v in d.items() if k != "宽基明细"}} for nm, d in LG.items()]
                      + [{"组": "A 的 16 种方向里事后最好 (上界)", "宽基(中位)": COMBO["宽基(中位)"].max(), "行业(中位)": COMBO["行业(中位)"].max()}])
LG_TAB.round(4).to_csv(OUT / "ts_r2_long_only.csv", index=False, encoding="utf-8")

# ── 事后诊断 (不在事前登记之内, 报告中单列): 规模这一维的作用 / 单个风格的解释力 ──
DIAG = {"规模 (单独)": {"规模": B["size"]}, "A + 规模": {**SETS["A 用户点名四个"], "规模": B["size"]},
        "四风格去掉高波低流": {CN[s]: S[s] for s in STY if s != "micro"}, "三风格 + 规模": {**{CN[s]: S[s] for s in STY if s != "micro"}, "规模": B["size"]}}
SINGLE = {**{f"四风格:{CN[s]}": {CN[s]: S[s]} for s in STY}, **{f"Barra:{BCN[k]}": {BCN[k]: B[k]} for k in L.BARRA}}
drows = []
for t in range(K0, T):
    ok = OK[t] & ~np.isnan(RET[t])
    y, w, one = RET[t][ok], np.sqrt(MV[t][ok]), np.ones((int(ok.sum()), 1))
    drows.append({nm: wls(y, np.hstack([one, stack(d, t, ok)]), w)[1] for nm, d in {**DIAG, **SINGLE}.items()})
DG = pd.DataFrame(drows, index=XS.index)
DIAG_TAB = pd.DataFrame([{"组": nm, "风格个数": len(d), "截面解释比例(月均)": float(DG[nm].mean())} for nm, d in DIAG.items()])
SINGLE_TAB = DG[list(SINGLE)].mean().sort_values(ascending=False).rename("单独一个风格的截面解释比例(月均)").round(4)
DIAG_TAB.round(4).to_csv(OUT / "posthoc_size_diagnostic.csv", index=False, encoding="utf-8")
SINGLE_TAB.to_csv(OUT / "posthoc_single_style_r2.csv", encoding="utf-8")

# ── 图 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
COLS = {"四风格": "#14181d", "A 用户点名四个": "#eb6834", "B 逐一匹配四个": "#2a78d6", "E Barra原料拼四风格": "#1baf7a", "C 有对应的八个": "#b9bec4", "D 全部十个": "#7a838d"}
SHORT = {"四风格": "我们的四风格", "A 用户点名四个": "A: 成长/价值/流动性/波动 (4)", "B 逐一匹配四个": "B: Beta/规模/杠杆/成长 (4)", "E Barra原料拼四风格": "E: Barra 原料拼的四风格 (4)",
         "C 有对应的八个": "C: Barra 八个", "D 全部十个": "D: Barra 全部十个"}
fig, axes = plt.subplots(2, 2, figsize=(15, 9.6))
ax = axes[0, 0]
for nm in ("D 全部十个", "A 用户点名四个", "B 逐一匹配四个", "E Barra原料拼四风格", "四风格"):
    y = XS[nm].rolling(12).mean()
    ax.plot(y.index, y, color=COLS[nm], lw=2.4 if nm == "四风格" else 1.4, ls="--" if nm == "D 全部十个" else "-", label=SHORT[nm])
ax.set_title("个股月收益的截面解释比例 (滚动 12 个月均值)", fontsize=11, loc="left"); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, ncol=2, loc="upper right")
ax = axes[0, 1]
for nm in ("A 用户点名四个", "B 逐一匹配四个", "E Barra原料拼四风格"):
    d = (XS["四风格"] - XS[nm]).cumsum() * 100
    ax.plot(d.index, d, color=COLS[nm], lw=1.8, label="四风格 减 " + SHORT[nm].split(" (")[0])
ax.axhline(0, color="#7a838d", lw=0.8)
ax.set_title("四风格相对对照组的截面解释比例之差 (逐月累加, 百分点; 向上 = 四风格更高)", fontsize=11, loc="left"); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left")
ax = axes[1, 0]
order = ["四风格", "A 用户点名四个", "B 逐一匹配四个", "E Barra原料拼四风格", "C 有对应的八个", "D 全部十个"]
x = np.arange(3)
vals = {nm: [XS[nm].mean() * 5, TS_TAB.set_index("组").loc[nm, "宽基(中位)"], TS_TAB.set_index("组").loc[nm, "行业(中位)"]] for nm in order}
for i, nm in enumerate(order):
    bars = ax.bar(x + (i - 2.5) * 0.14, vals[nm], width=0.13, color=COLS[nm], label=SHORT[nm], edgecolor="white", linewidth=0.6)
    for b_, v, raw in zip(bars, vals[nm], [XS[nm].mean(), vals[nm][1], vals[nm][2]]):
        ax.text(b_.get_x() + b_.get_width() / 2, v + 0.012, f"{raw:.3f}" if raw < 0.2 else f"{raw:.2f}", ha="center", va="bottom", fontsize=7.5, rotation=90)
ax.set_xticks(x); ax.set_xticklabels(["个股截面 (柱高 ×5, 标注为原值)", "宽基指数周超额 (5 个, 中位)", "申万一级行业周超额 (38 个, 中位)"], fontsize=9.5)
ax.set_ylim(0, 1.3); ax.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0]); ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=8.5, frameon=False, ncol=3, loc="upper left")
ax.set_title("三个层面的解释比例 (时序为纯因子收益口径)", fontsize=11, loc="left")
ax = axes[1, 1]
names = list(L.BROAD.values())
x = np.arange(len(names))
for i, nm in enumerate(order):
    ax.bar(x + (i - 2.5) * 0.14, [broad_detail[nm].get(n, np.nan) for n in names], width=0.13, color=COLS[nm], edgecolor="white", linewidth=0.6)
ax.set_xticks(x); ax.set_xticklabels(names); ax.set_ylim(0, 1.05); ax.grid(alpha=0.25, axis="y")
ax.set_title("各宽基指数相对中证全指的周超额被解释的比例", fontsize=11, loc="left")
fig.suptitle("四风格与 Barra 可对标风格的解释力对比 (样本外 2013-01 ~ 2026-06)", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "barra_benchmark.png", dpi=130)

summ = {"window": f"{sig[K0].date()} ~ {sig[-1].date()} ({T - K0} 期), 周 {len(wk_idx)} 个", "avg_stocks": float(XS["n"].mean()),
        "match_B": {CN[s]: {"Barra风格": BCN[k], "方向": "同向" if sg > 0 else "反向", "匹配窗口相关": round(float(C_pre.loc[CN[s], BCN[k]]), 3),
                            "样本外相关": round(float(C_oos.loc[CN[s], BCN[k]]), 3)} for s, (k, sg) in MATCH.items()},
        "xs": XS_TAB.to_dict("records"), "ts_factor_return": TS_TAB.to_dict("records"), "broad_detail_factor_return": broad_detail,
        "ts_long_only": LG_TAB.to_dict("records"), "broad_detail_long_only": {nm: d["宽基明细"] for nm, d in LG.items()},
        "best_direction_A": {"宽基": COMBO.sort_values("宽基(中位)").iloc[-1].to_dict(), "行业": COMBO.sort_values("行业(中位)").iloc[-1].to_dict()}}
(OUT / "r10_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 30)
print("窗口:", summ["window"], "| 月均股票数", round(summ["avg_stocks"]))
print("\n[B 组匹配]", json.dumps(summ["match_B"], ensure_ascii=False))
print("\n[样本外: 四风格得分与 Barra 暴露的截面相关 (月均)]\n", C_oos.round(2).to_string())
print("\n[截面解释力]\n", XS_TAB.round(4).to_string(index=False))
print("\n[分年截面解释比例]\n", YR.round(3).to_string())
print("\n[时序解释: 纯因子收益口径]\n", TS_TAB.round(3).to_string(index=False))
print("宽基明细:", json.dumps(broad_detail, ensure_ascii=False))
print("\n[时序解释: 多头指数口径]\n", LG_TAB.round(3).to_string(index=False))
print("宽基明细:", json.dumps(summ["broad_detail_long_only"], ensure_ascii=False))
print("\n[A 组 16 种方向]\n", COMBO.round(3).to_string(index=False))
print("\n[事后诊断: 规模这一维]\n", DIAG_TAB.round(4).to_string(index=False))
print("\n[事后诊断: 单个风格的截面解释比例]\n", SINGLE_TAB.to_string())
print("DONE")
