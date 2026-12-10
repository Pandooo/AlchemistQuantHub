"""r5 (SPEC.4.8): 出口在市场里的位置 —— 全市场层面的驱动 (X1) / 独立的风格 (X2) / 已融入现有风格 (X3)。
出口暴露 = 境外收入占比 (按公告日可见)。四风格用现行采用版第三版。描述性检验, 不改风格定义。"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "style_index_monitor" / "exploration"))
import style_lib as L  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

SRC = HERE.parents[2] / "style_index_monitor" / "rounds" / "r12" / "results"
OUT = HERE.parents[1] / "rounds" / "r5" / "results"
OUT.mkdir(parents=True, exist_ok=True)
STY, CN, KS, K0 = L.STYLES, L.CN, [-1, 0, 1, 2], 36
KCN = {-1: "宏观领先一季", 0: "同季", 1: "市场领先一季", 2: "市场领先两季"}
SW = {801010: "农林牧渔", 801030: "基础化工", 801040: "钢铁", 801050: "有色金属", 801080: "电子", 801110: "家用电器", 801120: "食品饮料", 801130: "纺织服饰", 801140: "轻工制造",
      801150: "医药生物", 801160: "公用事业", 801170: "交通运输", 801180: "房地产", 801200: "商贸零售", 801210: "社会服务", 801230: "综合", 801710: "建筑材料", 801720: "建筑装饰",
      801730: "电力设备", 801740: "国防军工", 801750: "计算机", 801760: "传媒", 801770: "通信", 801780: "银行", 801790: "非银金融", 801880: "汽车", 801890: "机械设备",
      801950: "煤炭", 801960: "石油石化", 801970: "环保", 801980: "美容护理"}
A = MatrixAdapter()
P = L.build_cache()
E = L.Engine(P)
sig, cols, entry = P["sig"], P["cols"], P["entry"]
U, MV, RET, DL, ind = E.univ, E.mv, P["ret"].values.astype(float), P["dlnpb"].values.astype(float), P["ind"].values
T = len(sig)
S = {s: pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=sig, columns=cols) for s in STY}

# ── 境外收入占比: 最近 6 个季度 (18 个月) 内披露的最新值; 未披露记 0 ──
f_ov = OUT / "overseas_share_sig.parquet"
if f_ov.exists():
    OV = pd.read_parquet(f_ov)
else:
    asof = L._AsOf(A, "gild_cn_eq_stock_mainoper_pit_overseas_income_share", cols)
    rows = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T_ in sig:
            C = asof.advance(T_)
            g = int(np.flatnonzero((~np.isnan(C)).any(axis=1)).max())
            rows.append(L._lastvalid(C[list(range(g - 5, g + 1))]))
    OV = pd.DataFrame(np.array(rows, dtype="float32"), index=sig, columns=cols)
    OV.to_parquet(f_ov)
ov_raw = OV.values.astype(float)
cover = np.array([(~np.isnan(ov_raw[t]) & U[t]).sum() / U[t].sum() for t in range(T)])
ov = np.where(U, np.nan_to_num(ov_raw), np.nan)
PICK = {s: E.picks(S[s]) for s in STY}
PICK["exp"] = E.picks(pd.DataFrame(ov, index=sig, columns=cols))


def port(k, p, w):
    w = w / w.sum()
    r = RET[k, p]; ok = ~np.isnan(r)
    ret = float(np.log1p((r[ok] * w[ok]).sum() / w[ok].sum()))
    v = DL[k, p]; okv = ~np.isnan(v)
    return ret, (float((v[okv] * w[okv]).sum() / w[okv].sum()) if okv.any() else 0.0)


rows = []
for k in range(T):
    r = {"date": entry[k] + pd.offsets.MonthEnd(0)}
    uu = np.flatnonzero(U[k])
    r["all|ret"], r["all|val"] = port(k, uu, np.sqrt(MV[k, uu]))
    for s in STY + ["exp"]:
        p = PICK[s][k]
        r[f"{s}|ret"], r[f"{s}|val"] = port(k, p, np.sqrt(MV[k, p]))
    p = PICK["exp"][k]
    r["exp_min_share"], r["exp_avg_share"] = float(ov[k, p].min()), float(ov[k, p].mean())
    sp = []                                                 # 行业内: 高于行业中位 减 不高于行业中位 (等权)
    for c in np.unique(ind[k, uu][~np.isnan(ind[k, uu])]):
        idx = uu[ind[k, uu] == c]
        if len(idx) < 20:
            continue
        hi = ov[k, idx] > np.median(ov[k, idx])
        if hi.sum() < 5 or (~hi).sum() < 5:
            continue
        sp.append(np.nanmean(RET[k, idx[hi]]) - np.nanmean(RET[k, idx[~hi]]))
    r["within|ret"] = float(np.mean(sp)) if sp else np.nan
    rows.append(r)
Mth = pd.DataFrame(rows).set_index("date")
Q = Mth.drop(columns=["exp_min_share", "exp_avg_share"]).groupby(pd.Grouper(freq="QE")).sum().loc["2010-03-31":"2026-06-30"]
for nm in ["all", "exp"] + STY:
    Q[f"{nm}|fund"] = Q[f"{nm}|ret"] - Q[f"{nm}|val"]
X = {(nm, part): Q[f"{nm}|{part}"] - Q[f"all|{part}"] for nm in ["exp"] + STY for part in ("ret", "val", "fund")}


# ── 宏观 ──
def load(name):
    df = A.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df[df.index.notna()].sort_index()
    return df[~df.index.duplicated(keep="last")]


def fill_jan(s):
    s = s.dropna().asfreq("ME").copy()
    for y in sorted(set(s.index.year)):
        j, f = pd.Timestamp(y, 1, 31), pd.Timestamp(y, 2, 1) + pd.offsets.MonthEnd(0)
        if j in s.index and f in s.index:
            if pd.isna(s[j]) and pd.notna(s[f]):
                s[j] = s[f]
            elif pd.notna(s[j]) and pd.notna(s[f]):
                s[j] = s[f] = (s[j] + s[f]) / 2
    return s


act = load("mkt_cn_macro_edb_activity_1m_indicator")
MQL = pd.DataFrame({"出口同比": fill_jan(act["exports_yoy"]).rolling(3).mean().resample("QE").last(), "进口同比": fill_jan(act["imports_yoy"]).rolling(3).mean().resample("QE").last()})
MQ = MQL.diff().loc["2009-12-31":"2026-12-31"]


def leadlag(y, x, k):
    d = pd.concat([y.rename("y"), x.shift(-k).rename("x")], axis=1).dropna()
    r = d.y.corr(d.x)
    h1, h2 = d.loc[:"2017"], d.loc["2018":]
    return {"n": len(d), "corr": r, "t": r * np.sqrt((len(d) - 2) / (1 - r * r)), "前半": h1.y.corr(h1.x), "后半": h2.y.corr(h2.x)}


def table(objs: dict, macro="出口同比"):
    rows = []
    for nm, y in objs.items():
        for k in KS:
            r = leadlag(y, MQ[macro], k)
            rows.append({"对象": nm, "宏观量": macro, "时间关系": KCN[k], "k": k, **r, "成立": bool(r["corr"] > 0 and abs(r["t"]) >= 2 and r["前半"] > 0 and r["后半"] > 0)})
    return pd.DataFrame(rows)


# X1 全市场
X1 = pd.concat([table({"全市场: 收益": Q["all|ret"], "全市场: 估值变动": Q["all|val"], "全市场: 基本面累积": Q["all|fund"]}, m) for m in ("出口同比", "进口同比")])
X1.round(3).to_csv(OUT / "x1_market.csv", index=False, encoding="utf-8")
# X2 出口暴露组合 / 行业内
X2 = pd.concat([table({"出口暴露组合: 超额": X[("exp", "ret")], "出口暴露组合: 估值变动": X[("exp", "val")], "出口暴露组合: 基本面累积": X[("exp", "fund")],
                       "行业内的出口暴露 (高减低)": Q["within|ret"], **{f"{CN[s]}: 超额": X[(s, "ret")] for s in STY}}, m) for m in ("出口同比", "进口同比")])
X2.round(3).to_csv(OUT / "x2_export_portfolios.csv", index=False, encoding="utf-8")

# ── X3 吸收程度 ──
SV = {s: S[s].values.astype(float) for s in STY}
WT = np.sqrt(MV)


def rank_z(x, mask):
    out = np.full(x.shape, np.nan)
    for t in range(x.shape[0]):
        m = mask[t] & ~np.isnan(x[t])
        r = pd.Series(x[t][m]).rank(pct=True).values
        out[t][m] = (r - r.mean()) / r.std()
    return out


def wls_r2(y, X_, w):
    sw_ = np.sqrt(w)
    b, *_ = np.linalg.lstsq(X_ * sw_[:, None], y * sw_, rcond=None)
    res = y - X_ @ b
    return 1 - np.sum(w * res ** 2) / np.sum(w * (y - np.average(y, weights=w)) ** 2)


zov = rank_z(ov, U)
XB = np.stack([P["B"][k].values for k in L.BARRA], axis=2).astype(float)
rows = []
for t in range(K0, T):
    ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(WT[t]) & ~np.isnan(zov[t]) & np.all([~np.isnan(SV[s][t]) for s in STY], axis=0) & ~np.isnan(XB[t]).any(axis=1) & ~np.isnan(ind[t])
    y, w, one = RET[t][ok], WT[t][ok], np.ones((int(ok.sum()), 1))
    X4 = np.column_stack([SV[s][t][ok] for s in STY]); z = zov[t][ok]
    zs = pd.Series(z); between = zs.groupby(ind[t][ok]).transform("mean").values; within = z - between
    b4 = wls_r2(y, np.hstack([one, X4]), w)
    r = {"四风格": b4, "五风格": wls_r2(y, np.hstack([one, X4, z[:, None]]), w), "Barra十个": wls_r2(y, np.hstack([one, XB[t][ok]]), w),
         "单独": wls_r2(y, np.hstack([one, z[:, None]]), w), "增量_同行业内": wls_r2(y, np.hstack([one, X4, within[:, None]]), w) - b4, "行业差异占方差": 1 - within.var() / z.var()}
    for s in STY:
        r[f"相关|{CN[s]}"] = float(np.corrcoef(z, SV[s][t][ok])[0, 1])
    rows.append(r)
X3 = pd.DataFrame(rows, index=sig[K0:])
inc_total = float((X3["五风格"] - X3["四风格"]).mean())
x3a = {"与各风格得分的截面相关": {s: round(float(X3[f"相关|{CN[s]}"].mean()), 3) for s in STY}, "行业差异占其截面方差": float(X3["行业差异占方差"].mean()),
       "单独解释比例%": float(X3["单独"].mean() * 100), "在四风格之上的增量%": inc_total * 100, "增量里同行业内部分的占比": float(X3["增量_同行业内"].mean() / inc_total),
       "截面解释力比_四风格": float(X3["四风格"].mean() / X3["Barra十个"].mean()), "截面解释力比_五风格": float(X3["五风格"].mean() / X3["Barra十个"].mean()), "覆盖率(披露地区构成)": float(cover[K0:].mean())}


def slice_panel(k0):
    Qp = dict(P)
    for key in ("sig", "entry", "exit"):
        Qp[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Qp[key] = P[key].iloc[k0:]
    Qp["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Qp


Eo = L.Engine(slice_panel(K0))
idx = pd.DataFrame({s: Eo.index(Eo.picks(S[s].iloc[K0:])) for s in STY})
idx["exp"] = Eo.index(Eo.picks(pd.DataFrame(ov, index=sig, columns=cols).iloc[K0:]))
ex_m = Eo._period(idx, "ME").sub(Eo.bench_m, axis=0).dropna()
Xr = np.column_stack([np.ones(len(ex_m)), ex_m[STY].values]); yr = ex_m["exp"].values
b, *_ = np.linalg.lstsq(Xr, yr, rcond=None)
res = yr - Xr @ b
se = np.sqrt(np.diag(np.linalg.inv(Xr.T @ Xr)) * res.var(ddof=Xr.shape[1]))
span = {"四风格对出口暴露组合月超额的解释比例": float(1 - res.var() / yr.var()), "截距年化%": float(b[0] * 1200), "截距t": float(b[0] / se[0]),
        "载荷": {CN[s]: round(float(b[i + 1]), 2) for i, s in enumerate(STY)}, "载荷t": {CN[s]: round(float(b[i + 1] / se[i + 1]), 1) for i, s in enumerate(STY)},
        "出口暴露组合年化超额%": float(np.log1p(Eo._period(idx["exp"], "ME")).sub(np.log1p(Eo.bench_m)).dropna().mean() * 1200),
        "与各风格月超额的相关": {CN[s]: round(float(ex_m["exp"].corr(ex_m[s])), 2) for s in STY}}
ts4 = Eo.ts_r2(Eo._period(idx[STY], "W-FRI").sub(Eo.ref_w, axis=0).dropna())
ts5 = Eo.ts_r2(Eo._period(idx, "W-FRI").sub(Eo.ref_w, axis=0).dropna())
five = {"宽基_四风格": float(pd.Series(ts4["broad"]).median()), "宽基_五风格": float(pd.Series(ts5["broad"]).median()), "行业_四风格": float(pd.Series(ts4["sw1"]).median()),
        "行业_五风格": float(pd.Series(ts5["sw1"]).median()), "宽基明细_四": {L.BROAD[k]: round(float(v), 3) for k, v in ts4["broad"].items()}, "宽基明细_五": {L.BROAD[k]: round(float(v), 3) for k, v in ts5["broad"].items()}}
sw4, sw5 = pd.Series(ts4["sw1"]), pd.Series(ts5["sw1"])
gain = (sw5 - sw4).sort_values(ascending=False)

# ── 5 出口落在哪些行业 ──
idx_q = P["idx_px"].resample("QE").last().pct_change()
rows = []
for c in P["sw_codes"]:
    col = f"{c}.INDX"
    if col not in idx_q.columns or int(c) not in SW:
        continue
    y = (np.log1p(idx_q[col]) - np.log1p(idx_q["000985.XSHG"])).loc["2010-03-31":"2026-06-30"]
    if y.notna().sum() < 40:
        continue
    m = (ind[K0:] == c) & U[K0:]
    r0, r1 = leadlag(y, MQ["出口同比"], 0), leadlag(y, MQ["出口同比"], 1)
    rows.append({"行业": SW[int(c)], "平均境外收入占比%": float(np.nanmean(np.where(m, ov[K0:], np.nan)) * 100), "同季相关": r0["corr"], "同季t": r0["t"], "市场领先一季相关": r1["corr"], "市场领先一季t": r1["t"],
                 "加入出口暴露后解释比例的变化": float(sw5.get(col, np.nan) - sw4.get(col, np.nan))})
IND = pd.DataFrame(rows).sort_values("平均境外收入占比%", ascending=False)
IND.round(3).to_csv(OUT / "x5_industries.csv", index=False, encoding="utf-8")
rho = {"行业的境外收入占比 与 行业对出口的同季相关 的秩相关": float(IND["平均境外收入占比%"].corr(IND["同季相关"], method="spearman")),
       "同上, 市场领先一季": float(IND["平均境外收入占比%"].corr(IND["市场领先一季相关"], method="spearman"))}
# 出口暴露组合的行业构成
comp = []
for t in range(K0, T):
    p = PICK["exp"][t]; w = np.sqrt(MV[t, p]); w = w / w.sum()
    comp.append(pd.Series(w).groupby(ind[t, p]).sum())
comp = pd.DataFrame(comp).fillna(0).mean().sort_values(ascending=False)
top_ind = "、".join(f"{SW.get(int(c), int(c))} {v * 100:.0f}%" for c, v in comp.head(6).items())

# ── 设第五个风格的四个条件 ──
x2 = X2[(X2["宏观量"] == "出口同比") & X2.k.isin([0, 1])]
c_i = bool(x2[x2["对象"].isin(["出口暴露组合: 超额", "行业内的出口暴露 (高减低)"])]["成立"].any())
c_ii = bool(span["四风格对出口暴露组合月超额的解释比例"] < 0.5)
c_iii = bool((x3a["截面解释力比_五风格"] - x3a["截面解释力比_四风格"]) >= 0.01 and five["宽基_五风格"] >= five["宽基_四风格"] and five["行业_五风格"] >= five["行业_四风格"])
c_iv = bool(x3a["行业差异占其截面方差"] < 0.5 or x2[x2["对象"] == "行业内的出口暴露 (高减低)"]["成立"].any())
verdict = {"i 宏观联系": c_i, "ii 未被吸收": c_ii, "iii 有增量": c_iii, "iv 是公司特征": c_iv, "四条同时满足": bool(c_i and c_ii and c_iii and c_iv)}

# ── 图 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 2, figsize=(15, 9.8))
zs = lambda s: (s - s.mean()) / s.std()  # noqa: E731
ax = axes[0, 0]
rel = (1 + idx["exp"]).cumprod() / (1 + Eo.bench).cumprod()
ax.plot(rel.index, rel, color="#14181d", lw=2.2, label="出口暴露组合 ÷ 中证全指全收益")
ax.axhline(1, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left")
ax.set_title("出口暴露组合 (境外收入占比最高 10%) 的相对净值, 2013-01 = 1", fontsize=11, loc="left")
ax = axes[0, 1]
e4 = X[("exp", "ret")].rolling(4).sum(); w4 = Q["within|ret"].rolling(4).sum(); m4 = MQL["出口同比"].loc[e4.index[0]:e4.index[-1]]
ax.plot(m4.index, zs(m4), color="#7a838d", lw=1.6, label="出口同比 (三月均, 水平)")
ax.plot(e4.index, zs(e4), color="#eb6834", lw=2.0, label="出口暴露组合的四季超额")
ax.plot(w4.index, zs(w4), color="#2a78d6", lw=1.6, label="行业内出口暴露 (高减低) 的四季收益")
ax.axhline(0, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=8.5, frameon=False, loc="upper left")
ax.set_title("出口与出口暴露的表现 (各自标准化)", fontsize=11, loc="left")
ax = axes[1, 0]
objs = ["全市场: 收益", "全市场: 基本面累积"]; objs2 = ["出口暴露组合: 超额", "行业内的出口暴露 (高减低)", "价值: 超额", "成长: 超额"]
src = pd.concat([X1[X1["宏观量"] == "出口同比"], X2[X2["宏观量"] == "出口同比"]])
xk = np.arange(len(KS))
for i, (nm, c) in enumerate(zip(objs + objs2, ["#7a838d", "#b9bec4", "#eb6834", "#2a78d6", "#1baf7a", "#eda100"])):
    d = src[src["对象"] == nm].set_index("k").loc[KS]
    ax.bar(xk + (i - 2.5) * 0.14, d["corr"], width=0.13, color=c, edgecolor="white", label=nm)
ax.axhline(0, color="#7a838d", lw=0.8)
for v in (0.25, -0.25):
    ax.axhline(v, color="#b9bec4", lw=0.8, ls=":")
ax.set_xticks(xk); ax.set_xticklabels([KCN[k] for k in KS]); ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=8, frameon=False, ncol=2, loc="lower left")
ax.set_title("各对象的季度表现 对 出口同比季内变化 的相关 (虚线约为 |t| = 2)", fontsize=10.5, loc="left")
ax = axes[1, 1]
d = IND.sort_values("平均境外收入占比%")
ax.barh(d["行业"], d["同季相关"], color=["#eb6834" if v >= 15 else "#b9bec4" for v in d["平均境外收入占比%"]], edgecolor="white")
for yv, (sh, cr) in enumerate(zip(d["平均境外收入占比%"], d["同季相关"])):
    ax.text(cr + (0.01 if cr >= 0 else -0.01), yv, f"{sh:.0f}%", va="center", ha="left" if cr >= 0 else "right", fontsize=7.5, color="#4a5158")
ax.axvline(0, color="#7a838d", lw=0.8); ax.grid(alpha=0.25, axis="x"); ax.tick_params(axis="y", labelsize=8)
ax.set_title("各行业指数超额与出口同比变化的同季相关 (自上而下按境外收入占比由高到低; 标注为占比, 橙色 ≥ 15%)", fontsize=10, loc="left")
fig.suptitle("出口在市场里的位置", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "exports.png", dpi=130)

summ = {"sample": [str(Q.index[0].date()), str(Q.index[-1].date()), len(Q)], "x3": x3a, "span": span, "five": five, "verdict": verdict, "rho_industry": rho, "export_portfolio_top_industries": top_ind,
        "export_portfolio_share": {"入选门槛(平均)": float(Mth["exp_min_share"].iloc[K0:].mean()), "成分平均占比": float(Mth["exp_avg_share"].iloc[K0:].mean())},
        "industry_gain_top": {SW.get(int(k.split(".")[0]), k): round(float(v), 3) for k, v in gain.head(6).items()}}
(OUT / "r5_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
fmt = lambda df: df.assign(c=[f"{c:+.2f}({t:+.1f}){'*' if ok else ''}" for c, t, ok in zip(df["corr"], df["t"], df["成立"])]).pivot_table(index=["宏观量", "对象"], columns="k", values="c", aggfunc="first").rename(columns=KCN)  # noqa: E731
print("样本:", summ["sample"], "| 披露地区构成的覆盖率", round(x3a["覆盖率(披露地区构成)"], 2), "| 出口暴露组合:", summ["export_portfolio_share"], "\n行业构成:", top_ind)
print("\n[X1 全市场]\n", fmt(X1).to_string())
print("\n[X2 出口暴露组合 / 行业内 / 四风格]\n", fmt(X2).to_string())
print("\n[X3 吸收程度]", json.dumps(x3a, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print("四风格对出口暴露组合的解释:", json.dumps(span, ensure_ascii=False, default=lambda v: round(float(v), 3)))
print("加入为第五个风格:", json.dumps(five, ensure_ascii=False, default=lambda v: round(float(v), 3)), "\n行业解释比例提高最多:", summ["industry_gain_top"])
print("\n[5 行业]\n", IND.round(2).to_string(index=False)); print(rho)
print("\n[设第五个风格的四个条件]", verdict)
print("DONE")
