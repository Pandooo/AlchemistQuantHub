"""第十六轮 (SPEC.4.47): 风格指数加规模下限 —— 可选池 = 流通市值从大到小累计覆盖全部可投股票流通市值 97.5% 的股票。
只限指数成分: 得分照旧在全部可投股票上算; 每个风格从可选池里取得分最高的 10% (按池子只数计, 至少 20 只), 流通市值平方根加权。
增量产物 (不改现行产物): rounds/r16/results/style_index_ret_daily_floor.csv、style_pick_pool_floor.parquet。
冻结样本另做检验: ① 公开指数周超额的调整后解释比例 (宽基 / 申万一级 / 公开风格指数, 新旧六风格) ② 可投资性 ③ 各风格表现与相关 ④ 小微与大市值的宏观假设。
用法 (项目根目录):
  PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r16_size_floor.py               # 冻结样本 + 检验
  STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r16_size_floor.py  # 延伸样本, 只出指数"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402

COVER = 0.975
OUT = L.PROJ / "rounds" / "r16" / "results"; OUT.mkdir(parents=True, exist_ok=True)
P = L.build_cache(); sig, cols, days = P["sig"], P["cols"], P["days"]
S, _ = N.five_style(P)
S["big"] = pd.read_parquet(N.R13 / "style_score_big.parquet").reindex(index=sig, columns=cols)
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]
CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长", "nation": "国家", "big": "大市值"}

# ── 可选池 ──
MV, U = P["mv"].values.astype("float64"), P["univ"].values
POOL = np.zeros_like(U, dtype=bool); cut = []
for k in range(len(sig)):
    ix = np.flatnonzero(U[k] & ~np.isnan(MV[k])); o = ix[np.argsort(-MV[k, ix], kind="stable")]
    cs = np.cumsum(MV[k, o]) / MV[k, o].sum(); n = int(np.searchsorted(cs, COVER, side="left")) + 1
    POOL[k, o[:n]] = True; cut.append((int(U[k].sum()), n, float(MV[k, o[n - 1]] / 1e8)))
CUT = pd.DataFrame(cut, index=sig, columns=["可投只数", "可选池只数", "门槛流通市值(亿)"])
pd.DataFrame(POOL.astype("int8"), index=sig, columns=cols).to_parquet(OUT / "style_pick_pool_floor.parquet")
CUT.round(2).to_csv(OUT / "pool_size.csv", encoding="utf-8")

# ── 新旧指数 ──
E0 = L.Engine(P, cover=None)                                              # 旧定义 (不设下限)
P2 = dict(P); P2["univ"] = pd.DataFrame(U & POOL, index=P["univ"].index, columns=P["univ"].columns)
E1 = L.Engine(P2, cover=None)                                             # 可选池已体现在 P2 的股票范围里
PK0 = {s: E0.picks(S[s]) for s in STY}; PK1 = {s: E1.picks(S[s]) for s in STY}
OLD = pd.DataFrame({s: E0.index(PK0[s]) for s in STY}); NEW = pd.DataFrame({s: E1.index(PK1[s]) for s in STY})
bench = E0.bench
stored = pd.read_csv(N.R13 / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
chk = {s: float((OLD[s] - stored[s].reindex(OLD.index)).abs().max()) for s in STY}
print("现行指数重建核对 (与存档日收益的最大绝对差):", {CN[s]: f"{v:.1e}" for s, v in chk.items()}, flush=True)
assert max(chk.values()) < 1e-6, chk
NEW.assign(bench=bench).to_csv(OUT / "style_index_ret_daily_floor.csv", encoding="utf-8")
print(f"{'延伸' if L.LIVE else '冻结'}样本 {sig[0].date()} ~ {sig[-1].date()}; 可选池只数 {CUT['可选池只数'].iloc[0]} → {CUT['可选池只数'].iloc[-1]}, 最近门槛 {CUT['门槛流通市值(亿)'].iloc[-1]:.1f} 亿", flush=True)
if L.LIVE:
    print("DONE (延伸样本只出指数)"); sys.exit(0)

# ════════════════════════ 检验 (冻结样本) ════════════════════════
sys.path.insert(0, str(HERE.parents[2] / "macro_style_framework" / "exploration"))
import macro_lib as ML  # noqa: E402
from quant_core.matrix import MatrixAdapter  # noqa: E402

a = MatrixAdapter()
SUMM = {"样本": [str(sig[0].date()), str(sig[-1].date())], "可选池": {"首期只数": int(CUT["可选池只数"].iloc[0]), "末期只数": int(CUT["可选池只数"].iloc[-1]),
        "末期门槛(亿)": float(CUT["门槛流通市值(亿)"].iloc[-1]), "门槛区间(亿)": [float(CUT["门槛流通市值(亿)"].min()), float(CUT["门槛流通市值(亿)"].max())]}}

# ① 公开指数周超额的调整后解释比例
qc = a.get_matrix("ricequant_cn_eq_index_quote_1d_close"); qc = qc.droplevel(0) if qc.index.nlevels > 1 else qc
PUB = {"国证成长": "399370.XSHE", "国证价值": "399371.XSHE", "大盘成长": "399372.XSHE", "大盘价值": "399373.XSHE", "小盘成长": "399376.XSHE", "小盘价值": "399377.XSHE",
       "沪深300成长": "000918.XSHG", "沪深300价值": "000919.XSHG", "中证红利": "000922.XSHG", "红利低波": "H30269.XSHG", "高贝塔": "H30351.XSHG", "低贝塔": "H30352.XSHG"}
BROAD = {"上证50": "000016.XSHG", "沪深300": "000300.XSHG", "中证500": "000905.XSHG", "中证1000": "000852.XSHG", "中证2000": "932000.INDX", "创业板指": "399006.XSHE", "科创50": "000688.XSHG"}
SW = [c for c in P["idx_px"].columns if str(c).startswith("801")]
day = OLD.index
pr = pd.concat([qc[[c for c in list(PUB.values()) + list(BROAD.values()) + ["000985.XSHG"] if c in qc.columns]], P["idx_px"][SW]], axis=1).loc[:day[-1]].pct_change().reindex(day)
REF = pr.sub(pr["000985.XSHG"], axis=0)
wk = lambda x: ((1 + x.fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1).where(x.notna().groupby(pd.Grouper(freq="W-FRI")).sum() > 0)  # noqa: E731
REFW = wk(REF); EX = {"现行": wk(OLD.sub(bench, axis=0)), "加下限": wk(NEW.sub(bench, axis=0))}


def ols_adj(y, X):
    ok = ~np.isnan(y) & ~np.isnan(X).any(axis=1); y, X = y[ok], X[ok]
    if len(y) < X.shape[1] + 24:
        return np.nan
    Z = np.column_stack([np.ones(len(y)), X]); b, *_ = np.linalg.lstsq(Z, y, rcond=None); e = y - Z @ b
    return 1 - (e.var() / y.var()) * (len(y) - 1) / (len(y) - X.shape[1] - 1)


rows = []
for g, mp in {"宽基": BROAD, "申万一级": {c: c for c in SW}, "公开风格指数": PUB}.items():
    for nm, code in mp.items():
        if code not in REFW.columns or np.isfinite(REFW[code]).sum() < 156:
            continue
        y = REFW[code].values
        rows.append({"组": g, "指数": nm, **{k: ols_adj(y, v.reindex(REFW.index)[STY].values) for k, v in EX.items()},
                     **{f"{k}·不含大市值": ols_adj(y, v.reindex(REFW.index)[STY[:5]].values) for k, v in EX.items()}})
TSR = pd.DataFrame(rows); TSR["差"] = TSR["加下限"] - TSR["现行"]
TSR.round(4).to_csv(OUT / "index_weekly_adj_r2.csv", index=False, encoding="utf-8")
med = TSR.groupby("组", sort=False)[["现行", "加下限", "差", "现行·不含大市值", "加下限·不含大市值"]].median()
verdict = bool((med["加下限"] - med["现行"] >= -0.02).all())
print("① 公开指数周超额的调整后解释比例 (中位数):\n", med.round(3).to_string(), "\n判定 (各组下降不超过 0.02):", "不损" if verdict else "受损", flush=True)
print(TSR[TSR["组"] != "申万一级"].round(3).to_string(index=False), flush=True)
SUMM["解释力中位数"] = json.loads(med.round(4).to_json(force_ascii=False)); SUMM["不损解释力"] = verdict

# ② 可投资性
amt = L._mat(a, "ricequant_cn_eq_stock_quote_1d_total_turnover").reindex(columns=cols)
A20 = L._at(amt.rolling(20, min_periods=10).mean(), sig, cols).values.astype("float64")


def invest(PK):
    out = {}
    for s in STY:
        nn, mvm, amm, tov, last_w = [], [], [], [], None
        for k, p in enumerate(PK[s]):
            nn.append(len(p)); mvm.append(np.nanmedian(MV[k, p]) / 1e8); amm.append(np.nanmedian(A20[k, p]) / 1e8)
            w = pd.Series(np.sqrt(MV[k, p]) / np.sqrt(MV[k, p]).sum(), index=p)
            if last_w is not None:
                tov.append(0.5 * w.subtract(last_w, fill_value=0).abs().sum())
            last_w = w
        out[s] = {"成分只数(均)": float(np.mean(nn)), "成分流通市值中位数(亿, 均)": float(np.mean(mvm)), "成分日均成交额中位数(亿, 均)": float(np.nanmean(amm)),
                  "最近一期: 成分流通市值中位数(亿)": float(mvm[-1]), "最近一期: 成分日均成交额中位数(亿)": float(amm[-1]), "月均单边换手%(按权重差近似)": float(np.mean(tov) * 100),
                  "_mv_series": mvm, "_amt_series": amm}
    return out


INV = {"现行": invest(PK0), "加下限": invest(PK1)}
IT = pd.DataFrame([{"口径": k, "风格": CN[s], **{c: v for c, v in d[s].items() if not c.startswith("_")}} for k, d in INV.items() for s in STY])
IT.round(2).to_csv(OUT / "investability.csv", index=False, encoding="utf-8")
print("② 可投资性:\n", IT.round(1).to_string(index=False), flush=True)


# ③ 表现与相关
def perf(r):
    x = np.log1p(r) - np.log1p(bench.reindex(r.index))
    m = x.groupby(pd.Grouper(freq="ME")).sum()
    nav = np.exp(x.cumsum()); dd = float((nav / nav.cummax() - 1).min() * 100)
    return {"年化超额%": float(m.mean() * 1200), "信息比率": float(m.mean() / m.std() * np.sqrt(12)), "超额最大回撤%": dd}


PF = pd.DataFrame([{"口径": k, "风格": CN[s], **perf(D[s])} for k, D in (("现行", OLD), ("加下限", NEW)) for s in STY])
PF.round(2).to_csv(OUT / "style_perf.csv", index=False, encoding="utf-8")
MX = {k: (np.log1p(D) .sub(np.log1p(bench), axis=0)).groupby(pd.Grouper(freq="ME")).sum() for k, D in (("现行", OLD), ("加下限", NEW))}
CORR = MX["加下限"].rename(columns=CN).corr(); CORR.round(3).to_csv(OUT / "monthly_excess_corr_floor.csv", encoding="utf-8")
same = {CN[s]: float(MX["现行"][s].corr(MX["加下限"][s])) for s in STY}
print("③ 表现:\n", PF.round(2).to_string(index=False), "\n新旧同一风格月超额相关:", {k: round(v, 3) for k, v in same.items()},
      "\n小微与大市值月超额相关: 现行 %.2f → 加下限 %.2f" % (MX["现行"]["micro"].corr(MX["现行"]["big"]), MX["加下限"]["micro"].corr(MX["加下限"]["big"])),
      "\n加下限后风格间相关:\n", CORR.round(2).to_string(), flush=True)
SUMM["表现"] = PF.round(3).to_dict("records"); SUMM["新旧同一风格月超额相关"] = same
SUMM["小微与大市值相关"] = {"现行": float(MX["现行"]["micro"].corr(MX["现行"]["big"])), "加下限": float(MX["加下限"]["micro"].corr(MX["加下限"]["big"]))}
SUMM["加下限后风格间最大绝对相关"] = float(CORR.where(~np.eye(len(CORR), dtype=bool)).abs().max().max())

# ④ 宏观假设 (总课题第九轮对小微、大市值的假设; 自然月, 止于 2026-06, 同总课题第三十四轮)
mm, short = ML.macro_monthly()
KEYS = [("m1_yoy", 1), ("m1_m2", 1), ("idle_share", 1), ("excess_liq", 1), ("excess_liq2", 1), ("pmi", -1), ("shibor3m", -1)]
HYP = [("micro", "货币活化", k, g) for k, g in KEYS] + [("big", "货币活化的反面", k, -g) for k, g in KEYS]
MAC = []
for k_, D in (("现行", OLD), ("加下限", NEW)):
    cal = (1 + D.loc[:"2026-06-30"]).groupby(pd.Grouper(freq="ME")).prod() - 1; cb = (1 + bench.loc[:"2026-06-30"]).groupby(pd.Grouper(freq="ME")).prod() - 1
    LX = np.log1p(cal[["micro", "big"]]).sub(np.log1p(cb), axis=0)
    t_ = ML.test_pairs(HYP, LX, mm, short); t_["倒序对照"] = ML.test_pairs(HYP, pd.DataFrame(LX.values[::-1], index=LX.index, columns=LX.columns), mm, short)["verdict"].values
    t_["口径"] = k_; MAC.append(t_)
MAC = pd.concat(MAC, ignore_index=True); MAC["风格"] = MAC["style"].map(CN)
MAC.round(4).to_csv(OUT / "macro_pairs.csv", index=False, encoding="utf-8")
print("④ 宏观假设:\n", MAC[["口径", "风格", "macro_name", "expect", "best_k", "best_r", "best_t", "verdict", "倒序对照"]].round(2).to_string(index=False), flush=True)
SUMM["宏观成立对数"] = {f"{k}·{CN[s]}": int(((MAC["口径"] == k) & (MAC["style"] == s) & (MAC["verdict"] == "成立")).sum()) for k in ("现行", "加下限") for s in ("micro", "big")}
SUMM["宏观倒序对照成立对数"] = {f"{k}·{CN[s]}": int(((MAC["口径"] == k) & (MAC["style"] == s) & (MAC["倒序对照"] == "成立")).sum()) for k in ("现行", "加下限") for s in ("micro", "big")}

# ── 图 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402


def logfmt(x):
    x.set_yscale("log"); x.yaxis.set_major_locator(LogLocator(subs=(1, 1.5, 2, 3, 5, 7)))
    x.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}")); x.yaxis.set_minor_formatter(NullFormatter())


plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
COL = {"lvd": "#2a78d6", "micro": "#eb6834", "valq": "#1baf7a", "growth": "#eda100", "nation": "#8a5cd6", "big": "#5b6b7f"}
fig, ax = plt.subplots(3, 2, figsize=(16, 15))
x = ax[0, 0]; x.plot(sig, CUT["可投只数"], color="#9aa3ad", lw=1.6, label="可投股票"); x.plot(sig, CUT["可选池只数"], color="#d1495b", lw=2.2, label="可选池 (累计覆盖 97.5%)")
x.axhline(1800, color="#9aa3ad", ls=":", lw=1); x.axhline(3800, color="#9aa3ad", ls=":", lw=1); x.text(sig[2], 1850, "1800", fontsize=9, color="#6b7280"); x.text(sig[2], 3850, "3800", fontsize=9, color="#6b7280")
x.set_title("可选池只数", loc="left", fontsize=12); x.legend(frameon=False, fontsize=9); x.grid(alpha=0.25)
x = ax[0, 1]; x.plot(sig, CUT["门槛流通市值(亿)"], color="#d1495b", lw=2); x.axhline(20, color="#9aa3ad", ls=":", lw=1); x.text(sig[2], 21, "20 亿", fontsize=9, color="#6b7280")
x.set_title("可选池的门槛 (最后入池股票的流通市值, 亿元)", loc="left", fontsize=12); x.grid(alpha=0.25)
for j, (s, ttl) in enumerate((("micro", "小微"), ("big", "大市值"))):
    x = ax[1, j]
    for k_, D, c, ls in (("现行", OLD, "#9aa3ad", "--"), ("加下限", NEW, COL[s], "-")):
        p = perf(D[s]); x.plot(D.index, np.exp((np.log1p(D[s]) - np.log1p(bench)).cumsum()), color=c, ls=ls, lw=2, label=f"{k_}: 年化超额 {p['年化超额%']:.1f}%, 信息比率 {p['信息比率']:.2f}, 超额回撤 {p['超额最大回撤%']:.1f}%")
    logfmt(x); x.axhline(1, color="#b9bec4", lw=0.8); x.legend(frameon=False, fontsize=9, loc="upper left"); x.grid(alpha=0.25)
    x.set_title(f"{ttl}指数相对中证全指全收益的净值 (对数坐标)", loc="left", fontsize=12)
x = ax[2, 0]
for s in STY:
    p = perf(NEW[s]); x.plot(NEW.index, np.exp((np.log1p(NEW[s]) - np.log1p(bench)).cumsum()), color=COL[s], lw=1.6, label=f"{CN[s]} {p['年化超额%']:+.1f}%")
logfmt(x); x.axhline(1, color="#b9bec4", lw=0.8); x.legend(frameon=False, fontsize=9, ncol=3, loc="upper left"); x.grid(alpha=0.25)
x.set_title("加下限后的六条风格指数 (相对中证全指全收益; 对数坐标)", loc="left", fontsize=12)
x = ax[2, 1]
for k_, c, ls in (("现行", "#9aa3ad", "--"), ("加下限", "#eb6834", "-")):
    x.plot(sig, INV[k_]["micro"]["_amt_series"], color=c, ls=ls, lw=2, label=f"小微 · {k_}")
logfmt(x); x.legend(frameon=False, fontsize=9); x.grid(alpha=0.25)
x.set_title("小微成分的日均成交额中位数 (过去 20 日, 亿元; 对数坐标)", loc="left", fontsize=12)
fig.suptitle(f"风格指数加规模下限 (流通市值累计覆盖 97.5%; {sig[0].date()} 至 {sig[-1].date()})", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(OUT / "size_floor.png", dpi=100)
(OUT / "r16_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print(json.dumps({k: SUMM[k] for k in ("可选池", "不损解释力", "小微与大市值相关", "宏观成立对数", "宏观倒序对照成立对数")}, ensure_ascii=False, indent=1))
print("DONE")
