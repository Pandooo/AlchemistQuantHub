"""r9 (SPEC.4.19): 四风格的状态量 —— 计算、核对、对未来 1/3/12 个月超额的预测力。只用信号月末已知的数据。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

SRC, OUT = L.PROJ / "rounds" / "r7" / "results", L.PROJ / "rounds" / "r9" / "results"
import os  # noqa: E402
if os.environ.get("STYLE_SRC"):                       # 在另一版四风格产物上重跑 (SPEC.4.30): 不覆盖本轮原结果
    SRC, OUT = Path(os.environ["STYLE_SRC"]), Path(os.environ["STYLE_OUT"])
OUT.mkdir(parents=True, exist_ok=True)
P = L.build_cache()
if os.environ.get("STYLE_FIVE"):                    # 五风格 (SPEC.4.43): 切换 L.STYLES / L.CN; 得分仍从 SRC 读
    import nation_lib as N
    N.five_style(P)
STY, CN = L.STYLES, L.CN
NS = {4: "四", 5: "五"}[len(STY)]
E = L.Engine(P)
sig, cols, T = P["sig"], P["cols"], len(P["sig"])
U, MV = E.univ, E.mv
S = {s: pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=sig, columns=cols) for s in STY}
PICK = {s: E.picks(S[s]) for s in STY}
a = MatrixAdapter()
pb = L._at(L._mat(a, "gild_cn_eq_stock_valuation_1d_pb").reindex(columns=cols), sig, cols).values.astype(float)
pe = L._at(L._mat(a, "gild_cn_eq_stock_valuation_1d_pe").reindex(columns=cols), sig, cols).values.astype(float)
lnpb = np.log(np.where(pb > 0, pb, np.nan))
ep = np.clip(np.where(pe != 0, 1.0 / pe, np.nan), -0.3, 0.3)
amt = np.nan_to_num(np.exp(P["D"]["M2"].values.astype(float)))
px = P["px"]
pos = {d: i for i, d in enumerate(px.index)}
spos = [pos[d] for d in sig]
PX = px.values.astype(float)
ind = P["ind"].values


def wavg(v, w):
    ok = ~np.isnan(v) & ~np.isnan(w)
    return float((v[ok] * w[ok]).sum() / w[ok].sum()) if ok.any() else np.nan


rows = {s: [] for s in STY}
prev = {s: None for s in STY}
prev_iw = {s: None for s in STY}
for t in range(T):
    uu = np.flatnonzero(U[t])
    wu = np.sqrt(MV[t, uu])
    if t > 0:
        mret = PX[spos[t]] / PX[spos[t - 1]] - 1
        dr = PX[spos[t - 1] + 1: spos[t] + 1] / PX[spos[t - 1]: spos[t]] - 1               # 当月日收益
        dr = dr - np.nanmean(dr[:, uu], axis=1, keepdims=True)                              # 减去全域当日均值
    for s in STY:
        p = PICK[s][t]
        w = np.sqrt(MV[t, p]); w = w / w.sum()
        r = {"date": sig[t]}
        r["X1"] = wavg(lnpb[t, p], w) - wavg(lnpb[t, uu], wu)
        r["X2"] = float(np.nanmedian(ep[t, p]) - np.nanmedian(ep[t, uu]))
        r["X3"] = float((amt[t, p].sum() / amt[t, uu].sum()) / (MV[t, p].sum() / MV[t, uu].sum()))
        if t > 0:
            x = dr[:, p]; ok = ~np.isnan(x).any(axis=0)
            x = x[:, ok]
            if x.shape[1] > 20 and x.shape[0] > 10:
                vi = x.var(axis=0, ddof=1); n = x.shape[1]
                vp = x.mean(axis=1).var(ddof=1)
                r["X4"] = float((vp - vi.mean() / n) / (vi.mean() * (1 - 1 / n)))
            r["X5"] = float(np.nanstd(mret[p]) / np.nanstd(mret[uu]))
        r["X6"] = np.nan if prev[s] is None else float(1 - len(np.intersect1d(p, prev[s])) / len(p))
        iw = pd.Series(w, index=ind[t, p]).groupby(level=0).sum()
        r["X7"] = float(iw.nlargest(3).sum())
        r["X8"] = np.nan if prev_iw[s] is None else float(iw.sub(prev_iw[s], fill_value=0).abs().sum() / 2)
        r["X9"] = float(np.nanmean(S[s].values[t, p]))
        r["top_ind"] = "/".join(L_ for L_ in [str(int(c)) for c in iw.nlargest(3).index])
        rows[s].append(r); prev[s], prev_iw[s] = p, iw
X = {s: pd.DataFrame(rows[s]).set_index("date") for s in STY}
# 趋势 (对照) 与 之后的超额
d = pd.read_csv(SRC / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
cal = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1
lxc = np.log1p(cal[STY]).sub(np.log1p(cal["bench"]), axis=0)
fdays = pd.DatetimeIndex(pd.Series(d.index, index=d.index).groupby([d.index.year, d.index.month]).first().values)
hold = {}
for t in sig:
    b = fdays[fdays > t]
    if len(b) >= 2:
        seg = d.loc[(d.index > b[0]) & (d.index <= b[1])]
        hold[t] = np.log1p((1 + seg).prod() - 1)
Hl = pd.DataFrame(hold).T
FX = Hl[STY].sub(Hl["bench"], axis=0)                                                       # 信号月 t 之后一个持有期的对数超额
for s in STY:
    m = lxc[s].copy(); m.index = [sig[sig <= i][-1] if (sig <= i).any() else i for i in m.index]
    m = m[~m.index.duplicated()].reindex(X[s].index)
    X[s]["T1"], X[s]["T12"] = m, m.rolling(12).sum()
VARS = ["X1", "X2", "X3", "X4", "X5", "X6", "X7", "X8", "X9", "T1", "T12"]
VCN = {"X1": "估值溢价(市净率)", "X2": "盈利收益率差", "X3": "成交拥挤度", "X4": "内部同涨同跌", "X5": "内部离散", "X6": "成分更替率", "X7": "行业集中度", "X8": "行业构成变动",
       "X9": "头部得分", "T1": "过去1个月超额", "T12": "过去12个月超额"}
EXPECT = {"X1": -1, "X2": 1, "X3": -1, "X4": -1, "X5": 0, "X6": 0, "X7": -1, "X8": 0, "X9": 0, "T1": 1, "T12": 1}
pd.concat({CN[s]: X[s][VARS].rename(columns=VCN) for s in STY}, axis=1).round(4).to_csv(OUT / "state_variables_monthly.csv", encoding="utf-8")
PCT = {s: X[s][VARS].expanding(min_periods=36).rank(pct=True) for s in STY}                  # 只用当月为止的历史
pd.concat({CN[s]: PCT[s].rename(columns=VCN) for s in STY}, axis=1).round(3).to_csv(OUT / "state_variables_percentile.csv", encoding="utf-8")

# ════════ 核对: 水平与时点 ════════
SWN = {801780: "银行", 801120: "食品饮料", 801080: "电子", 801730: "电力设备", 801750: "计算机", 801150: "医药生物", 801890: "机械设备", 801030: "基础化工", 801160: "公用事业",
       801170: "交通运输", 801950: "煤炭", 801790: "非银金融", 801110: "家用电器", 801880: "汽车", 801740: "国防军工", 801760: "传媒", 801050: "有色金属", 801180: "房地产", 801720: "建筑装饰", 801770: "通信"}
print("状态量水平 (样本均值 / 2015-05 / 2021-02 / 2024-01 / 最新):")
for v in VARS[:9]:
    print(f"  {VCN[v]:12s}", " | ".join(f"{CN[s]} {X[s][v].mean():.2f}/{X[s][v].loc['2015-05-29']:.2f}/{X[s][v].loc['2021-02-26']:.2f}/{X[s][v].loc['2024-01-31']:.2f}/{X[s][v].iloc[-1]:.2f}" for s in STY))
print("前三大行业:", {CN[s]: {str(dt)[:7]: "、".join(SWN.get(int(c), c) for c in X[s].loc[dt, "top_ind"].split("/")) for dt in ("2015-05-29", "2021-02-26", str(sig[-1].date()))} for s in STY})


# ════════ 检验 ════════
def fwd(s, h):
    return FX[s].rolling(h).sum().shift(-(h - 1))


def spear_t(x, y, h):
    dd = pd.concat([x, y], axis=1).dropna()
    if len(dd) < 40:
        return np.nan, np.nan, 0
    r = dd.iloc[:, 0].corr(dd.iloc[:, 1], method="spearman")
    ne = max(len(dd) / h, 6)
    return float(r), float(r * np.sqrt((ne - 2) / max(1 - r * r, 1e-9))), len(dd)


recs = []
for v in VARS:
    for s in STY:
        for h in (1, 3, 12):
            x, y = PCT[s][v], fwd(s, h)
            r, t_, n = spear_t(x, y, h)
            dd = pd.concat([x.rename("x"), y.rename("y")], axis=1).dropna()
            lo, mid, hi = dd[dd.x <= 1 / 3].y, dd[(dd.x > 1 / 3) & (dd.x < 2 / 3)].y, dd[dd.x >= 2 / 3].y
            k = 12 / h * 100
            h1, h2 = dd.loc[:"2019"], dd.loc["2020":]
            r1 = h1.x.corr(h1.y, method="spearman") if len(h1) > 24 else np.nan
            r2 = h2.x.corr(h2.y, method="spearman") if len(h2) > 24 else np.nan
            up = PCT[s]["T12"].reindex(dd.index) > 0.5
            uh, ul = dd[up & (dd.x >= 2 / 3)].y, dd[up & (dd.x <= 1 / 3)].y
            recs.append({"状态量": VCN[v], "var": v, "风格": CN[s], "期限月": h, "n": n, "秩相关": round(r, 3), "t": round(t_, 2), "低档年化%": round(float(lo.mean() * k), 1),
                         "中档年化%": round(float(mid.mean() * k), 1), "高档年化%": round(float(hi.mean() * k), 1), "高减低%": round(float((hi.mean() - lo.mean()) * k), 1),
                         "单调": bool((lo.mean() <= mid.mean() <= hi.mean()) or (lo.mean() >= mid.mean() >= hi.mean())),
                         "前半相关": round(float(r1), 2), "后半相关": round(float(r2), 2), "两段同号": bool(np.sign(r1) == np.sign(r2)),
                         "趋势向上时_高减低%": round(float((uh.mean() - ul.mean()) * k), 1) if len(uh) > 5 and len(ul) > 5 else np.nan, "预期方向": EXPECT[v]})
RT = pd.DataFrame(recs)
RT.to_csv(OUT / "state_variable_tests.csv", index=False, encoding="utf-8")
summ = []
for v in VARS:
    for h in (1, 3, 12):
        g = RT[(RT["var"] == v) & (RT["期限月"] == h)]
        sgn = np.sign(g["秩相关"])
        maj = 1 if (sgn > 0).sum() >= (sgn < 0).sum() else -1
        summ.append({"状态量": VCN[v], "期限月": h, "预期": {1: "+", -1: "−", 0: "不预设"}[EXPECT[v]], f"{NS}风格平均秩相关": round(float(g["秩相关"].mean()), 3),
                     "同号风格数": int((sgn == maj).sum()), "多数方向": "+" if maj > 0 else "−", "|t|≥2的风格数": int((g["t"].abs() >= 2).sum()),
                     "两段都同号的风格数": int(g["两段同号"].sum()), "三档单调的风格数": int(g["单调"].sum()), f"高减低年化%_{NS}风格均值": round(float(g["高减低%"].mean()), 1),
                     "趋势向上时高减低%_均值": round(float(g["趋势向上时_高减低%"].mean()), 1),
                     "方向与预期": "一致" if EXPECT[v] == maj else ("不预设" if EXPECT[v] == 0 else "相反")})
SM = pd.DataFrame(summ)
SM["成立"] = (SM["同号风格数"] >= 3) & (SM["两段都同号的风格数"] >= 3) & (SM["方向与预期"] != "相反")
SM.to_csv(OUT / "state_variable_summary.csv", index=False, encoding="utf-8")
ntest = len(RT[~RT["var"].isin(["T1", "T12"])]); nsig = int((RT[~RT["var"].isin(["T1", "T12"])]["t"].abs() >= 2).sum())
pd.set_option("display.width", 250)
print(f"\n状态量检验 {ntest} 个 (不含趋势对照), |t|≥2 的 {nsig} 个, 纯运气约 {ntest * 0.0455:.1f} 个")
print("\n" + SM.to_string(index=False))
sig_rows = RT[RT["t"].abs() >= 2].sort_values("t", key=abs, ascending=False)
print("\n|t|≥2 的明细:\n" + sig_rows[["状态量", "风格", "期限月", "秩相关", "t", "低档年化%", "中档年化%", "高档年化%", "前半相关", "后半相关", "趋势向上时_高减低%"]].to_string(index=False))
(OUT / "r9_summary.json").write_text(json.dumps({"n_tests": ntest, "n_sig": nsig, "luck": round(ntest * 0.0455, 1), "summary": summ}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

# ════════ 时序图 ════════
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
COL = {"lvd": "#2a78d6", "micro": "#eb6834", "valq": "#1baf7a", "growth": "#eda100", "nation": "#8a5cd6"}
show = ["X1", "X2", "X3", "X4", "X5", "X6", "X7", "X9"]
fig, axes = plt.subplots(4, 2, figsize=(13, 13), sharex=True)
for ax, v in zip(axes.ravel(), show):
    for s in STY:
        y = X[s][v].rolling(3, min_periods=1).mean() if v in ("X4", "X5", "X6") else X[s][v]
        ax.plot(y.index, y, color=COL[s], lw=1.4, label=CN[s])
    ax.set_title(VCN[v] + ("  (3 个月平滑)" if v in ("X4", "X5", "X6") else ""), fontsize=11, loc="left"); ax.grid(alpha=0.25)
    if v in ("X1", "X2"):
        ax.axhline(0, color="#7a838d", lw=0.8)
    if v == "X3":
        ax.axhline(1, color="#7a838d", lw=0.8)
axes[0, 0].legend(ncol=len(STY), fontsize=9, frameon=False, loc="upper left")
fig.suptitle(NS + "风格的状态量 (月末值)", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.98))
fig.savefig(OUT / "state_variables.png", dpi=130)
