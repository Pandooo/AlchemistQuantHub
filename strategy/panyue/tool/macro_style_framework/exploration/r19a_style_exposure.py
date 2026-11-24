"""r19a (SPEC.4.34 之一、二): 上证 50 / 沪深 300 / 中证 500 / 中证 1000 的历史风格暴露; 南方君信混合 (005741) 按持仓算的风格暴露。
暴露 = 持仓按权重加权的风格得分 (全市场截面标准分) − 全市场流通市值加权的同一数字。宽基用成分内流通市值加权近似指数权重。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r19a_style_exposure.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r17_lib as RL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

OUT = PL.ROUNDS / "r19" / "results"
OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx(); a = MatrixAdapter()
TS, TR = RL.cut_index(C.sig)
sig, cols, n, U, MV = C.sig[:TS], C.cols, C.n, C.U, C.MV
Z = np.stack([C.S5[s].values.astype(float) for s in STY], axis=2)                 # 月 × 股票 × 5, 全市场截面标准分 (缺失保留)
FUND, FUND_NAME = "005741", "南方君信灵活配置混合A"
DOM = {"上证50": ("sse50", "000016"), "沪深300": ("hs300", "000300"), "中证500": ("csi500", "000905"), "中证1000": ("csi1000", "000852")}


def member(name, rq):
    m = a.get_matrix(f"gild_cn_eq_stock_universe_1d_{name}_member")
    if m.index.nlevels > 1:
        m = m.droplevel([x for x in m.index.names if x != m.index.names[-1]])
    try:                                                                         # 聚源成分表最后一日之后用米筐同一指数的成分表接上 (同 r16)
        e = a.get_matrix(f"ricequant_cn_eq_stock_universe_1d_index_{rq}_xshg_member")
        if e.index.nlevels > 1:
            e = e.droplevel([x for x in e.index.names if x != e.index.names[-1]])
        m = pd.concat([m, e.loc[e.index > m.index.max()]]).sort_index()
    except Exception as exc:  # noqa: BLE001
        print("  米筐成分表不可用:", name, type(exc).__name__)
    return PL.L._at(m.reindex(columns=cols), C.sig, cols, 5).fillna(0).values[:TS] > 0


def exposure(W):
    """W: 月 × 股票 的权重 (可不归一)。返回 月 × 5 的加权风格得分与有得分部分的权重占比。"""
    out, cov = np.full((TS, 5), np.nan), np.full(TS, np.nan)
    for t in range(TS):
        w = W[t]
        if w.sum() <= 0:
            continue
        for k in range(5):
            ok = (w > 0) & ~np.isnan(Z[t, :, k])
            if ok.sum() >= 5:
                out[t, k] = (w[ok] * Z[t, ok, k]).sum() / w[ok].sum()
        ok = (w > 0) & ~np.isnan(Z[t]).any(axis=1); cov[t] = w[ok].sum() / w.sum()
    return out, cov


MKT, _ = exposure(np.where(U[:TS], MV[:TS], 0.0))                                # 全市场流通市值加权
rows, EXP = [], {}
for dn, (g, rq) in DOM.items():
    M = member(g, rq)
    e, cov = exposure(np.where(M, np.nan_to_num(MV[:TS]), 0.0))
    EXP[dn] = pd.DataFrame(e - MKT, index=sig, columns=[CN[s] for s in STY])
    EXP[dn]["成分只数"] = M.sum(axis=1); EXP[dn]["有风格得分的权重占比"] = cov
    EXP[dn].loc[EXP[dn]["成分只数"] < 30, [CN[s] for s in STY]] = np.nan
    print(dn, "成分只数 (首/末):", int(M[0].sum()), int(M[-1].sum()), "| 覆盖 (均):", round(float(np.nanmean(cov)), 3), flush=True)
pd.concat(EXP, names=["域", "date"]).round(4).to_csv(OUT / "domain_style_exposure.csv", encoding="utf-8")

# 南方君信: 半年报 / 年报的全部持仓
H = a.load_frame("gild_cn_fund_portfolio_detail_ootv_long").reset_index()
H = H[H["fundcode"] == FUND].copy()
H["sym"] = H["stockcode"].astype(str).str.zfill(6) + H["stockexchange"].map({"SH": ".XSHG", "SZ": ".XSHE", "BJ": ".BJSE"}).fillna("")
pos = {c: i for i, c in enumerate(cols)}
frows = []
for d, g in H.groupby("biz_date"):
    t = int(np.searchsorted(sig, d, side="right") - 1)
    if t < 0 or t >= TS or (d - sig[t]).days > 5:
        continue
    j = g["sym"].map(pos); ok = j.notna()
    w = np.zeros(n); w[j[ok].astype(int).values] = g.loc[ok, "marketvalue"].values
    e, cov = np.full(5, np.nan), np.nan
    zt = Z[t]; m = (w > 0) & ~np.isnan(zt).any(axis=1)
    if m.sum() >= 5:
        e = (w[m, None] * zt[m]).sum(axis=0) / w[m].sum() - MKT[t]; cov = w[m].sum() / g["marketvalue"].sum()
    frows.append({"报告期": d, **{CN[s]: e[k] for k, s in enumerate(STY)}, "持股只数": int(len(g)), "股票占净值%": float(g["ratioinnv"].sum() * 100), "有风格得分的市值占比": cov,
                  "市值中位数(亿)": float(np.nanmedian(MV[t, j[ok].astype(int).values]) / 1e8) if ok.any() else np.nan})
FE = pd.DataFrame(frows).set_index("报告期"); FE.round(4).to_csv(OUT / "fund_005741_style_exposure_holdings.csv", encoding="utf-8")
summ = {"sig_last": str(sig[-1].date()), "domains_latest_0630": {dn: EXP[dn][[CN[s] for s in STY]].iloc[TR - 1].round(3).to_dict() for dn in DOM},
        "domains_mean": {dn: EXP[dn][[CN[s] for s in STY]].mean().round(3).to_dict() for dn in DOM}, "fund": {"code": FUND, "name": FUND_NAME, "n_reports": int(len(FE)), "latest": FE.iloc[-1].round(3).to_dict() | {"报告期": str(FE.index[-1].date())}}}
(OUT / "r19a_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 2, figsize=(18, 10.5), sharey=True)
for ax, dn in zip(axes.ravel(), DOM):
    E = EXP[dn].iloc[:TR]                                                        # 7 月末截面低波红利、高波低流各缺一个特征 (预期股息率、散户交易占比), 得分有跳变, 图只画到 6 月末
    for s in STY:
        ax.plot(E.index, E[CN[s]], color=PL.COL[s], lw=2.0, label=CN[s])
    ax.axhline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.set_title(f"{dn}: 相对全市场的风格暴露", loc="left", fontsize=13)
    last = E[[CN[s] for s in STY]].dropna().iloc[-1]
    ax.text(0.99, 0.03, "  ".join(f"{k} {v:+.2f}" for k, v in last.items()), transform=ax.transAxes, ha="right", fontsize=9.5, color="#3a4048")
axes[0, 0].legend(ncol=5, frameon=False, fontsize=10.5, loc="upper left"); axes[0, 0].set_ylabel("暴露 (标准分)"); axes[1, 0].set_ylabel("暴露 (标准分)")
fig.suptitle(f"四个宽基的历史风格暴露: 成分流通市值加权的风格得分, 减去全市场流通市值加权的同一数字 ({sig[0].date()} 至 {sig[TR - 1].date()}, 月末)", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "domain_style_exposure.png", dpi=110)

fig = plt.figure(figsize=(18, 6.4)); gs = fig.add_gridspec(2, 2, width_ratios=[2.2, 1])
ax = fig.add_subplot(gs[:, 0])
for s in STY:
    ax.plot(FE.index, FE[CN[s]], color=PL.COL[s], lw=2.2, marker="o", ms=5, label=CN[s])
ax.axhline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(ncol=5, frameon=False, fontsize=10.5, loc="upper left"); ax.set_ylabel("暴露 (标准分)")
ax.set_title(f"{FUND_NAME} ({FUND}): 按半年报、年报全部持仓算的风格暴露 (相对全市场)", loc="left", fontsize=12.5)
ax = fig.add_subplot(gs[0, 1]); ax.bar(FE.index, FE["持股只数"], width=120, color="#9aa1a9"); ax.grid(alpha=0.25, axis="y"); ax.set_title("持股只数", loc="left", fontsize=12)
ax = fig.add_subplot(gs[1, 1]); ax.plot(FE.index, FE["股票占净值%"], color="#14181d", lw=1.8, marker="o", ms=4); ax.set_ylim(0, 100); ax.grid(alpha=0.25); ax.set_title("股票占净值 (%)", loc="left", fontsize=12)
fig.tight_layout(); fig.savefig(OUT / "fund_005741_style_exposure.png", dpi=110)
pd.set_option("display.width", 250)
for dn in DOM:
    print(dn, "均值:", EXP[dn][[CN[s] for s in STY]].mean().round(2).to_dict(), "| 6 月末:", EXP[dn][[CN[s] for s in STY]].iloc[TR - 1].round(2).to_dict())
print(FE.round(3).to_string())
print("DONE")
