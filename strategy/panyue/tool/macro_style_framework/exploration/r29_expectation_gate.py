"""r29 第一步 (SPEC.4.56): 宏观预期量与五风格相对强弱的先后检验 (闸门)。

风格: 五条风格指数 (风格子项目 r13 延伸产物) 相对「五风格等权」的月度对数超额, 3 个月累计。
预期量 (事前登记的 26 对, 方向写死):
  预期变化 = 发布前共识 − 上期实际; 预期差 = 实际 − 共识 (社融、新增贷款用相对共识的比例);
  花旗中国经济意外指数 (月末值); 风格成分的分析师盈利预期修正 (朝阳永续一致预期净利润 3 个月变化, 成分中位数减全市场中位数)。
「3 个月」的统一处理: 水平量 (意外指数) 取 3 个月变化; 本身就是变化量的 (预期变化、预期差) 取 3 个月平均 (= 其累计水平的 3 个月变化); 盈利预期修正本身即 3 个月变化率。
时点: 报告期 p 的共识与实际按「p 月末 + 20 天」可见 (同 mkt 宏观面板) → 记在 p 的下一个月末; GDP 季末 + 25 天; 意外指数与盈利预期取月末当日值。
闸门: 时滞 −6/−3/−1/0 (预期量领先或同步) 里最强的相关方向与事前一致且 |t| ≥ 2 才通过; 全部不通过则本线止步。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r29_expectation_gate.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_lib as PL  # noqa: E402
from port_lib import CN, L, STY  # noqa: E402
from quant_core.matrix import MatrixAdapter  # noqa: E402

OUT = PL.ROUNDS / "r29" / "results"; OUT.mkdir(parents=True, exist_ok=True)
A = MatrixAdapter()
END = pd.Timestamp("2026-07-31")                                     # 数据统一截止 (SPEC.4.31)
KS, LEAD = [-6, -3, -1, 0, 1, 3, 6], [-6, -3, -1, 0]
ME = pd.date_range("2006-01-31", END, freq="ME")
SPLIT = "2018"


def biz(name: str) -> pd.DataFrame:
    df = A.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df[df.index.notna()].sort_index()
    return df[~df.index.duplicated(keep="last")]


def vis_m(s: pd.Series) -> pd.Series:
    """月度报告期序列 → 月末可见序列 (报告期 p 记在下一个月末)。"""
    return s.reindex(ME).shift(1)


def vis_q(s: pd.Series) -> pd.Series:
    """季度报告期序列 → 月末可见序列 (季末 + 25 天 → 下一个月末, 向后沿用到下个季度可见前)。"""
    s = s.dropna(); s.index = s.index + pd.offsets.MonthEnd(1)
    return s.reindex(ME).ffill(limit=2)


def m3(s: pd.Series) -> pd.Series:
    return s.rolling(3, min_periods=2).mean()


# ── 宏观: 实际值与共识 ──
act = biz("mkt_cn_macro_edb_activity_1m_indicator"); cre = biz("mkt_cn_macro_edb_credit_1m_indicator")
con = biz("mkt_cn_macro_edb_consensus_1m_indicator"); ifc = biz("ifind_cn_macro_edb_forecast_1m_indicator")
gdp = biz("mkt_cn_macro_edb_gdp_1q_indicator"); gcon = biz("mkt_cn_macro_edb_consensus_1q_indicator")
PAIRS_M = {   # 键: (实际值, 共识)
    "cpi": (act["cpi_yoy"], con["cpi_yoy_consensus"]), "ppi": (act["ppi_yoy"], con["ppi_yoy_consensus"]),
    "fai": (act["fai_ytd_yoy"], con["fai_ytd_yoy_consensus"]), "retail": (act["retail_sales_yoy"], con["retail_sales_yoy_consensus"]),
    "exports": (act["exports_yoy"], con["exports_yoy_consensus"]), "pmi": (act["pmi_manufacturing"], ifc["pmi_forecast"]),
    "m1": (cre["m1_yoy"], ifc["m1_yoy_forecast"]),
}
#: 登记了但取不到数据的三对 (工业增加值 / 社融 / 新增贷款的预测经 iFinD MCP 按名称取数时稳定命中实际值序列, 未收录; 不换口径补)
MISSING = [("低波红利", "工业增加值预期差"), ("成长", "社融预期差 (比例)"), ("成长", "新增贷款预期差 (比例)")]
RAW = {}
for k, (a_, c_) in PAIRS_M.items():
    a_, c_ = a_.reindex(ME), c_.reindex(ME)
    RAW[f"{k}_exp"] = vis_m(c_ - a_.shift(1)); RAW[f"{k}_sur"] = vis_m(a_ - c_)
RAW["cpi_ppi_exp"] = RAW["cpi_exp"] - RAW["ppi_exp"]
ga, gc = gdp["real_gdp_yoy"].dropna(), gcon["real_gdp_yoy_consensus"].reindex(gdp["real_gdp_yoy"].dropna().index)
RAW["gdp_exp"] = vis_q(gc - ga.shift(1)); RAW["gdp_sur"] = vis_q(ga - gc)
X = pd.DataFrame({k: (v if k.startswith("gdp") else m3(v)) for k, v in RAW.items()})          # 变化量 → 3 个月平均; GDP 为最近一季
cit = A.get_matrix("ifind_cn_macro_edb_citi_surprise_1d_indicator")
cit.index = cit.index.get_level_values(0)
citm = cit["citi_surprise_cn"].resample("ME").last().reindex(ME)
X["citi"] = citm - citm.shift(3)                                                               # 水平量 → 3 个月变化
NAME = {"cpi_exp": "CPI 预期变化", "ppi_exp": "PPI 预期变化", "ppi_sur": "PPI 预期差", "fai_exp": "固投预期变化", "fai_sur": "固投预期差",
        "retail_sur": "社零预期差", "exports_exp": "出口预期变化", "exports_sur": "出口预期差", "pmi_exp": "PMI 预期变化", "pmi_sur": "PMI 预期差",
        "ip_sur": "工业增加值预期差", "m1_exp": "M1 预期变化", "m1_sur": "M1 预期差", "tsf_sur": "社融预期差 (比例)", "loans_sur": "新增贷款预期差 (比例)",
        "cpi_ppi_exp": "CPI 减 PPI 的预期变化", "gdp_exp": "GDP 预期变化", "gdp_sur": "GDP 预期差", "citi": "花旗意外指数 3 个月变化"}

# ── 风格: 相对五风格等权的月度对数超额 ──
d = pd.read_csv(L.PROJ / "rounds" / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True).loc["2010-01-01":END]
mret = (1 + d[STY]).groupby(pd.Grouper(freq="ME")).prod() - 1
LX = np.log1p(mret).sub(np.log1p(mret.mean(axis=1)), axis=0)
Y3 = LX.rolling(3).sum()

# ── 风格成分的盈利预期修正 ──
C = PL.Ctx()
picks = {s: C.E.picks(C.S5[s]) for s in STY}
cnp = A.get_matrix("gogoal_cn_eq_stock_consensus_by_year_con_np", keep_ann=True)
cnp = cnp.reindex(columns=C.cols)
print(f"[盈利预期] 一致预期净利润 {cnp.shape}, 面板股票覆盖 {int(cnp.notna().any().sum())} / {len(C.cols)}", flush=True)
bizl = cnp.index.get_level_values("biz_date"); annl = cnp.index.get_level_values("ann_date")
FY = {}
for y in range(2008, 2029):
    m = bizl == pd.Timestamp(f"{y}-12-31")
    if m.any():
        sub = cnp[m]; sub.index = annl[m]
        FY[y] = sub[~sub.index.duplicated(keep="last")].sort_index()


def asof_np(y: int, T: pd.Timestamp) -> np.ndarray:
    f = FY.get(y)
    if f is None:
        return np.full(len(C.cols), np.nan)
    i = f.index.searchsorted(T, side="right") - 1
    return f.iloc[: i + 1].ffill().iloc[-1].values.astype(float) if i >= 0 else np.full(len(C.cols), np.nan)


REV = {s: {} for s in STY}
for k, T in enumerate(C.sig):
    if T < pd.Timestamp("2009-06-30") or T > END:
        continue
    T3 = T - pd.DateOffset(months=3); r = np.zeros(len(C.cols)); wsum = np.zeros(len(C.cols))
    for y, w in ((T.year, (12 - T.month) / 12), (T.year + 1, T.month / 12)):
        if w <= 0:
            continue
        a_, b_ = asof_np(y, T), asof_np(y, T3)
        rr = np.where((b_ > 0) & np.isfinite(a_), np.clip(a_ / b_ - 1, -1, 1), np.nan)
        ok = ~np.isnan(rr); r[ok] += w * rr[ok]; wsum[ok] += w
    rev = np.where(wsum > 0, r / np.where(wsum > 0, wsum, 1), np.nan)
    mkt = np.nanmedian(rev[C.U[k]])
    for s in STY:
        p = picks[s][k]
        if len(p):
            REV[s][T + pd.offsets.MonthEnd(0)] = float(np.nanmedian(rev[p]) - mkt)          # 交易日月末 → 日历月末 (与宏观量、风格序列同索引)
REVD = pd.DataFrame(REV).reindex(ME)
for s in STY:
    X[f"rev_{s}"] = REVD[s]; NAME[f"rev_{s}"] = f"{CN[s]}成分的盈利预期修正"

# ── 事前登记的 26 对 (SPEC.4.56), 其中 3 对数据缺失 ──
HYP = ([("lvd", k, -1) for k in ("pmi_exp", "gdp_exp", "fai_exp", "citi", "pmi_sur", "gdp_sur", "fai_sur")] + [("lvd", "rev_lvd", 1)]
       + [("micro", "m1_exp", 1), ("micro", "m1_sur", 1), ("micro", "pmi_exp", -1), ("micro", "rev_micro", 1)]
       + [("valq", "cpi_ppi_exp", 1), ("valq", "retail_sur", 1), ("valq", "rev_valq", 1)]
       + [("growth", "pmi_exp", 1), ("growth", "gdp_exp", 1), ("growth", "rev_growth", 1)]
       + [("nation", "ppi_exp", 1), ("nation", "ppi_sur", 1), ("nation", "exports_exp", 1), ("nation", "exports_sur", 1), ("nation", "rev_nation", 1)])


def hac_corr(y, x, lag=5):
    ok = ~(np.isnan(y) | np.isnan(x)); y, x = y[ok], x[ok]; n = len(y)
    if n < 30 or x.std() == 0:
        return np.nan, np.nan, n
    ys, xs = (y - y.mean()) / y.std(), (x - x.mean()) / x.std()
    b = float((xs * ys).mean()); u = xs * (ys - b * xs); s = float((u * u).sum())
    for j in range(1, lag + 1):
        s += 2 * (1 - j / (lag + 1)) * float((u[j:] * u[:-j]).sum())
    return b, b / (np.sqrt(max(s, 1e-12)) / float((xs * xs).sum())), n


def gate(Y: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for s, key, sgn in HYP:
        y = Y[s]; x = X[key]
        rec = {"风格": CN[s], "预期量": NAME[key], "键": key, "事前方向": "+" if sgn > 0 else "−"}
        best = bestm = None
        for k in KS:
            r, t, n = hac_corr(y.values.astype(float), x.shift(-k).reindex(y.index).values.astype(float))
            rec[f"r{k:+d}"], rec[f"t{k:+d}"] = r, t
            if np.isnan(r):
                continue
            tgt = LEAD if k <= 0 else None
            if k <= 0 and (best is None or r * sgn > best[1] * sgn):
                best = (k, r, t, n)
            if k > 0 and (bestm is None or abs(r) > abs(bestm[1])):
                bestm = (k, r, t)
        rec["领先或同步·最强时滞"], rec["相关"], rec["t"], rec["月数"] = best if best else (np.nan,) * 4
        rec["通过"] = bool(best and np.sign(best[1]) == sgn and abs(best[2]) >= 2)
        if best:
            k = best[0]; a_, b_ = y.loc[:str(int(SPLIT) - 1)], y.loc[SPLIT:]
            rec["前段相关"] = hac_corr(a_.values.astype(float), x.shift(-k).reindex(a_.index).values.astype(float))[0]
            rec["后段相关"] = hac_corr(b_.values.astype(float), x.shift(-k).reindex(b_.index).values.astype(float))[0]
        rec["市场领先·最强时滞"], rec["市场领先·相关"], rec["市场领先·t"] = bestm if bestm else (np.nan,) * 3
        rows.append(rec)
    return pd.DataFrame(rows)


RES = gate(Y3)
PLACEBO = {L_: int(gate(Y3.shift(L_))["通过"].sum()) for L_ in (24, 36, 48, 60, 72)}
RES.round(3).to_csv(OUT / "gate_pairs.csv", index=False, encoding="utf-8")
X.round(5).to_csv(OUT / "expectation_vars.csv", encoding="utf-8")
summ = {"对数": len(RES), "数据缺失的对": MISSING, "通过": int(RES["通过"].sum()), "通过的对": RES[RES["通过"]][["风格", "预期量", "领先或同步·最强时滞", "相关", "t", "前段相关", "后段相关"]].round(3).to_dict("records"),
        "平移对照_通过数": PLACEBO, "平移对照_均值": float(np.mean(list(PLACEBO.values()))),
        "市场领先更强的对数": int(((RES["市场领先·相关"].abs() > RES["相关"].abs()) & (RES["市场领先·t"].abs() >= 2)).sum()),
        "各量起止": {k: [str(X[k].first_valid_index().date()) if X[k].first_valid_index() is not None else None, str(X[k].last_valid_index().date()) if X[k].last_valid_index() is not None else None] for k in X.columns}}
(OUT / "gate_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(RES[["风格", "预期量", "事前方向", "r-6", "r-3", "r-1", "r+0", "r+1", "r+3", "r+6", "领先或同步·最强时滞", "相关", "t", "月数", "通过", "前段相关", "后段相关", "市场领先·最强时滞", "市场领先·相关", "市场领先·t"]].round(2).to_string())
print(json.dumps({k: v for k, v in summ.items() if k != "各量起止"}, ensure_ascii=False, indent=1, default=str))

# ── 图: 每对的时滞相关剖面 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(1, 5, figsize=(24, 7), sharey=True)
for ax, s in zip(axes, STY):
    sub = RES[RES["风格"] == CN[s]]
    for _, r in sub.iterrows():
        prof = [r[f"r{k:+d}"] * (1 if r["事前方向"] == "+" else -1) for k in KS]
        ax.plot(KS, prof, marker="o", lw=2.2 if r["通过"] else 1.0, label=f"{r['预期量']}{' ✓' if r['通过'] else ''}")
    ax.axhline(0, color="k", lw=0.6); ax.axvline(0.5, color="grey", ls="--", lw=0.8)
    ax.set_title(f"{CN[s]}", loc="left", fontsize=13); ax.set_xticks(KS); ax.grid(alpha=0.25); ax.legend(fontsize=8.5, frameon=False, loc="lower left")
    ax.set_xlabel("时滞 (月; 负 = 预期量领先, 正 = 风格领先)")
axes[0].set_ylabel("相关 × 事前方向 (正 = 方向与假设一致)")
fig.suptitle(f"宏观预期量与风格 3 个月相对强弱的时滞相关 (虚线左侧 = 闸门检验区; 粗线 = 通过; 样本至 {END.date()})", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.93)); fig.savefig(OUT / "gate_leadlag.png", dpi=90); plt.close(fig)
print("DONE")
