"""r18b (SPEC.4.37 之一): 残差增强改看两件事 —— 纯多头的实际收益; 把市场与五个风格的贡献扣掉之后的 alpha 是否稳定。
组合每期的 alpha = 持仓权重 × 个股残差收益之和 (残差 = 个股收益对五个风格得分做截面回归的残差); 实际收益 = 市场部分 + 风格贡献 + alpha − 换仓费用。
另算残差增强因子的纯因子收益 (与五个风格一起回归时因子上的系数)。读 r18 存下的持仓权重与合成分, 不重新选因子。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r18b_alpha_stability.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r17_lib as RL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r18" / "results"
C = PL.Ctx()
TS, TR = RL.cut_index(C.sig)
T0, sig, n, T = RL.T0, C.sig, C.n, C.T
U, MV, RET = C.U, C.MV, C.RET
ART = np.load(OUT / "residual_artifacts.npz", allow_pickle=False)
WCFG, CFG, SC = ART["W"], [str(x) for x in ART["configs"]], ART["SC"]
ind = np.nan_to_num(C.P["ind"].values, nan=-1).astype(int)
SZ = np.stack([np.nan_to_num(C.S5[s].values.astype(float)) for s in STY], axis=2)
per = sig[T0:TR]

# ---------- 1. 每期的截面回归: 残差收益 (两个口径)、市场部分 (截距)、五个风格的当期收益、残差增强因子的纯因子收益
RES = {k: np.zeros((T, n)) for k in ("只扣五风格", "再扣行业与市值")}
F0, FSTY, FPURE = np.full(T, np.nan), np.full((T, len(STY)), np.nan), np.full(T, np.nan)
for t in range(T0, TR):
    idx = np.flatnonzero(U[t] & ~np.isnan(RET[t])); y = RET[t, idx]
    X = np.column_stack([np.ones(len(idx)), SZ[t, idx]])
    b = np.linalg.pinv(X) @ y; RES["只扣五风格"][t, idx] = y - X @ b; F0[t], FSTY[t] = b[0], b[1:]
    X2 = np.column_stack([X, np.log(MV[t, idx])] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])
    RES["再扣行业与市值"][t, idx] = y - X2 @ (np.linalg.pinv(X2) @ y)
    z = SC[t, idx]; ok = ~np.isnan(z)
    if ok.sum() > 200:
        zz = (z[ok] - z[ok].mean()) / z[ok].std()
        FPURE[t] = (np.linalg.pinv(np.column_stack([X[ok], zz])) @ y[ok])[-1]


def decompose(W: np.ndarray) -> pd.DataFrame:
    """逐期: 实际净收益、毛收益、换仓费用、市场部分、风格贡献、alpha (两个口径)。"""
    W = W.copy(); W[TR:] = 0
    r = C.run(W, T0).iloc[:TR - T0]
    a1 = np.array([(W[t] * RES["只扣五风格"][t]).sum() for t in range(T0, TR)]); a2 = np.array([(W[t] * RES["再扣行业与市值"][t]).sum() for t in range(T0, TR)])
    expo = np.array([(W[t][:, None] * SZ[t]).sum(axis=0) for t in range(T0, TR)])
    sty = (expo * FSTY[T0:TR]).sum(axis=1)
    return pd.DataFrame({"净收益": r["net"].values, "毛收益": r["gross"].values, "费用": (r["gross"] - r["net"]).values, "市场": F0[T0:TR], "风格": sty, "alpha": a1, "alpha_再扣行业市值": a2,
                         "换手": r["turn"].values}, index=per)


def stats(d: pd.DataFrame) -> dict:
    net = d["净收益"]; v = (1 + net).cumprod(); yr = (1 + net).groupby(net.index.year).prod() - 1
    a = d["alpha"] - d["费用"]                                                    # 扣费后的 alpha
    ca = a.cumsum(); ya = a.groupby(a.index.year).sum()
    h1, h2 = a[a.index < RL.H2], a[a.index >= RL.H2]
    o = {"实际年化%": float(v.iloc[-1] ** (12 / len(net)) - 1) * 100, "实际最大回撤%": float((v / v.cummax() - 1).min() * 100), "正收益的年份占比%": float((yr > 0).mean() * 100), "月度为正%": float((net > 0).mean() * 100),
         "最差年份%": float(yr.min() * 100), "市场部分年化%": float(d["市场"].mean() * 1200), "风格贡献年化%": float(d["风格"].mean() * 1200), "alpha年化%(扣费前)": float(d["alpha"].mean() * 1200),
         "费用年化%": float(d["费用"].mean() * 1200), "alpha年化%": float(a.mean() * 1200), "alpha信息比率": float(a.mean() / a.std() * np.sqrt(12)), "alpha月度为正%": float((a > 0).mean() * 100),
         "alpha为负的年份": int((ya < 0).sum()), "alpha最差年份%": float(ya.min() * 100), "alpha累计最大回撤%": float((ca - np.maximum.accumulate(np.maximum(ca, 0))).min() * 100),
         "前段alpha年化%": float(h1.mean() * 1200), "后段alpha年化%": float(h2.mean() * 1200), "alpha年化%(再扣行业市值, 扣费后)": float((d["alpha_再扣行业市值"] - d["费用"]).mean() * 1200),
         "月均换手%": float(d["换手"].iloc[1:].mean() * 100)}
    o["alpha稳定"] = bool(o["alpha月度为正%"] >= 60 and o["alpha为负的年份"] == 0 and o["alpha信息比率"] >= 1 and o["前段alpha年化%"] > 0 and o["后段alpha年化%"] > 0)
    return o


PORT = {c: WCFG[i] for i, c in enumerate(CFG)}
REF = {f"对照: {CN[s]}风格指数": C.weights_from_picks(C.E.picks(C.S5[s])) for s in STY}
Wm = np.where(U, np.nan_to_num(MV), 0.0); Wm = (Wm / np.maximum(Wm.sum(axis=1, keepdims=True), 1e-12)).astype(np.float32)
REF["对照: 全市场流通市值加权"] = Wm
rows, DEC = [], {}
for name, W in {**PORT, **REF}.items():
    d = decompose(W); DEC[name] = d
    rows.append({"组合": name, **stats(d)})
TAB = pd.DataFrame(rows); TAB.round(3).to_csv(OUT / "alpha_stability.csv", index=False, encoding="utf-8")
ALPHA = pd.DataFrame({k: (v["alpha"] - v["费用"]) for k, v in DEC.items()}); ALPHA.index = C.exit[T0:TR]
ALPHA.round(6).to_csv(OUT / "alpha_series.csv", encoding="utf-8")
YA = pd.DataFrame({k: (v["alpha"] - v["费用"]).groupby(v.index.year).sum() * 100 for k, v in DEC.items() if not k.startswith("对照")}).T
YA.round(2).to_csv(OUT / "alpha_by_year.csv", encoding="utf-8")
fp = pd.Series(FPURE[T0:TR], index=per)
pure = {"月均%": float(fp.mean() * 100), "年化%": float(fp.mean() * 1200), "t值": float(fp.mean() / fp.std() * np.sqrt(len(fp))), "信息比率": float(fp.mean() / fp.std() * np.sqrt(12)), "月度为正%": float((fp > 0).mean() * 100),
        "为负的年份": int((fp.groupby(fp.index.year).sum() < 0).sum()), "累计最大回撤%": float((fp.cumsum() - np.maximum.accumulate(np.maximum(fp.cumsum(), 0))).min() * 100)}
main = TAB[~TAB["组合"].str.startswith("对照")]
tiers = {f"实际回撤 ≤ {c}%": int((main["实际最大回撤%"] >= -c).sum()) for c in (10, 15, 20)}
summ = {"sample": [str(per[0].date()), str(per[-1].date())], "pure_factor_return": pure, "n_stable": int(main["alpha稳定"].sum()), "n_configs": int(len(main)), "configs_within_actual_drawdown": tiers,
        "actual_drawdown_range": [float(main["实际最大回撤%"].min()), float(main["实际最大回撤%"].max())], "table": json.loads(TAB.round(3).to_json(orient="records", force_ascii=False))}
(OUT / "r18b_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
SHOW = ["行业×市值分层·市值加权·每层保留 1/5", "只按行业分层·市值平方根加权·保留 1/10", "不分层·市值平方根加权·取前 5%", "不分层·等权·取前 5%"]
SC4 = ["#2a78d6", "#1baf7a", "#eda100", "#eb6834"]
fig, axes = plt.subplots(2, 2, figsize=(21, 13))
ax = axes[0, 0]
for c, col in zip(SHOW, SC4):
    u = TAB.set_index("组合").loc[c]; v = ALPHA[c].cumsum() * 100
    ax.plot(v.index, v, color=col, lw=2.3, label=f"{c.replace('·', ' · ')}\n   每年 {u['alpha年化%']:+.1f}%, 月度为正 {u['alpha月度为正%']:.0f}%, 为负的年份 {int(u['alpha为负的年份'])} 个, 累计最大回撤 {u['alpha累计最大回撤%']:.1f}%")
for s in STY:
    v = ALPHA[f"对照: {CN[s]}风格指数"].cumsum() * 100; ax.plot(v.index, v, color="#b8bdc4", lw=1.0)
ax.plot([], [], color="#b8bdc4", lw=1.0, label="对照: 五条风格指数自己的 alpha (细灰线)")
ax.axhline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=9.2, frameon=False, loc="upper left"); ax.set_ylabel("累计 alpha (%, 各期相加)")
ax.set_title("累计 alpha: 实际收益扣掉市场部分与五个风格的贡献之后 (已扣换仓费用)", loc="left", fontsize=12.5)
ax = axes[0, 1]
for c, col in zip(SHOW, SC4):
    v = (1 + DEC[c]["净收益"]).cumprod(); u = TAB.set_index("组合").loc[c]
    ax.plot(C.exit[T0:TR], v, color=col, lw=2.2, label=f"{c.replace('·', ' · ')}: 年化 {u['实际年化%']:+.1f}%, 最大回撤 {u['实际最大回撤%']:.0f}%")
v = (1 + DEC["对照: 全市场流通市值加权"]["净收益"]).cumprod(); u = TAB.set_index("组合").loc["对照: 全市场流通市值加权"]
ax.plot(C.exit[T0:TR], v, color="#14181d", lw=1.6, ls="--", label=f"对照: 全市场流通市值加权: 年化 {u['实际年化%']:+.1f}%, 最大回撤 {u['实际最大回撤%']:.0f}%")
ax.set_yscale("log"); ax.grid(alpha=0.25, which="both"); ax.legend(fontsize=9.2, frameon=False, loc="upper left"); ax.set_title("实际净值 (纯多头, 不对冲, 扣费后; 对数坐标)", loc="left", fontsize=12.5)
ax = axes[1, 0]
names = [c for c in CFG]; M = TAB.set_index("组合").loc[names]
y = np.arange(len(names)); left_p, left_n = np.zeros(len(names)), np.zeros(len(names))
for col, key, lab in (("#6b7280", "市场部分年化%", "市场"), ("#8a5cd6", "风格贡献年化%", "五个风格的贡献"), ("#eb6834", "alpha年化%(扣费前)", "alpha (扣费前)"), ("#b8bdc4", "费用年化%", "换仓费用")):
    val = M[key].values * (-1 if key == "费用年化%" else 1)
    base_ = np.where(val >= 0, left_p, left_n); ax.barh(y, val, left=base_, color=col, label=lab, height=0.62)
    left_p = np.where(val >= 0, left_p + val, left_p); left_n = np.where(val < 0, left_n + val, left_n)
ax.set_yticks(y); ax.set_yticklabels([c.replace("·", " · ") for c in names], fontsize=9.5); ax.invert_yaxis(); ax.axvline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25, axis="x")
ax.legend(ncol=4, fontsize=9.5, frameon=False, loc="lower right"); ax.set_xlabel("年化贡献 (%, 各期均值 × 12)"); ax.set_title("实际收益从哪里来: 12 个配置的拆分", loc="left", fontsize=12.5)
ax = axes[1, 1]
yrs = [int(c) for c in YA.columns]; wb = 0.2
for i, (c, col) in enumerate(zip(SHOW, SC4)):
    ax.bar(np.arange(len(yrs)) + (i - 1.5) * wb, YA.loc[c].values, wb, color=col, label=c.replace("·", " · "))
ax.set_xticks(np.arange(len(yrs))); ax.set_xticklabels(yrs); ax.axhline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=9, frameon=False, loc="upper left")
ax.set_title("分年度的 alpha (%, 扣费后)", loc="left", fontsize=12.5)
fig.suptitle(f"残差增强: 实际收益与 alpha 的稳定性 ({per[0].date()} 至 {C.exit[TR - 1].date()}; alpha = 持仓权重 × 个股残差收益)", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "alpha_stability.png", dpi=105)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 34)
print(TAB.round(2).to_string(index=False))
print("纯因子收益:", json.dumps(pure, ensure_ascii=False)); print("实际回撤档内的配置数:", tiers, "| alpha 稳定的配置数:", summ["n_stable"], "/", summ["n_configs"])
print(YA.round(1).to_string())
print("DONE")
