"""第十七轮之二 (SPEC.4.50–4.51): 小微两项特征换成原始数据自建后, 与替换前 (外部因子版) 的对照。只读两份产物, 不重算风格:
旧 = logs/runs/backup_before_selfbuilt_20261125/results_before.tar; 新 = 当前冻结样本产物 (rounds/r12、r13)。
报告: 小微得分截面秩相关、指数成分重合、各风格表现; 公开指数周超额的解释比例 (三组, 同第十六轮); 小微与大市值的宏观假设 (同第十六轮)。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r17b_selfbuilt_compare.py"""
from __future__ import annotations

import io
import json
import sys
import tarfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import style_lib as L  # noqa: E402

assert not L.LIVE, "对照用冻结样本"
TAR = L.ROOT / "logs" / "runs" / "backup_before_selfbuilt_20261125" / "results_before.tar"
OUT = L.PROJ / "rounds" / "r17" / "results"; OUT.mkdir(parents=True, exist_ok=True)
tf = tarfile.open(TAR); NAMES = tf.getnames()


def old(rel: str) -> bytes:
    hit = [n for n in NAMES if n.endswith(rel) and "/live/" not in n]
    assert len(hit) == 1, (rel, hit)
    return tf.extractfile(hit[0]).read()


P = L.build_cache(); sig, cols, U = P["sig"], P["cols"], P["univ"].values
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]
CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长", "nation": "国家", "big": "大市值"}
R13 = L.PROJ / "rounds" / "r13" / "results"
IDX = {"替换前": pd.read_csv(io.BytesIO(old("style_index_monitor/rounds/r13/results/style_index_ret_daily.csv")), index_col=0, parse_dates=True),
       "自建": pd.read_csv(R13 / "style_index_ret_daily.csv", index_col=0, parse_dates=True)}
SO = pd.read_parquet(io.BytesIO(old("style_index_monitor/rounds/r13/results/style_score_micro.parquet"))).reindex(index=sig, columns=cols)
SN = pd.read_parquet(R13 / "style_score_micro.parquet").reindex(index=sig, columns=cols)
bench = IDX["自建"]["bench"]
SUMM = {}

# ── 1 小微得分与指数 ──
rc = []
for k in range(36, len(sig)):
    m = U[k] & SO.notna().values[k] & SN.notna().values[k]
    rc.append(pd.Series(SO.values[k][m]).rank().corr(pd.Series(SN.values[k][m]).rank()))
E = L.Engine(P); po, pn = E.picks(SO), E.picks(SN)
ov = [len(np.intersect1d(a, b)) / max(len(a), 1) for a, b in zip(po, pn)]
SUMM["小微得分截面秩相关(均值/最低)"] = [float(np.nanmean(rc)), float(np.nanmin(rc))]
SUMM["小微指数成分重合(均值/最低)"] = [float(np.mean(ov)), float(np.min(ov))]


def perf(r):
    x = np.log1p(r) - np.log1p(bench.reindex(r.index)); m = x.groupby(pd.Grouper(freq="ME")).sum(); nav = np.exp(x.cumsum())
    return {"年化超额%": float(m.mean() * 1200), "信息比率": float(m.mean() / m.std() * np.sqrt(12)), "超额最大回撤%": float((nav / nav.cummax() - 1).min() * 100)}


PF = pd.DataFrame([{"口径": k, "风格": CN[s], **perf(D[s])} for k, D in IDX.items() for s in STY])
same = {CN[s]: float(IDX["替换前"][s].corr(IDX["自建"][s])) for s in STY}
SUMM["新旧指数日收益相关"] = same
PF.round(3).to_csv(OUT / "compare_style_perf.csv", index=False, encoding="utf-8")
w = pd.read_csv(R13 / "feature_weights_monthly.csv", index_col=0, parse_dates=True)
wo = pd.read_csv(io.BytesIO(old("style_index_monitor/rounds/r13/results/feature_weights_monthly.csv")), index_col=0, parse_dates=True)
mc = [c for c in w.columns if c.startswith(("高波低流:", "小微:"))]
SUMM["小微特征权重(2013起均值) 替换前"] = wo[[c for c in wo.columns if c.startswith(("高波低流:", "小微:"))]].loc["2013":].mean().round(3).to_dict()
SUMM["小微特征权重(2013起均值) 自建"] = w[mc].loc["2013":].mean().round(3).to_dict()

# ── 2 公开指数周超额的解释比例 (同第十六轮) ──
from quant_core.matrix import MatrixAdapter  # noqa: E402

a = MatrixAdapter()
qc = a.get_matrix("ricequant_cn_eq_index_quote_1d_close"); qc = qc.droplevel(0) if qc.index.nlevels > 1 else qc
PUB = {"国证成长": "399370.XSHE", "国证价值": "399371.XSHE", "大盘成长": "399372.XSHE", "大盘价值": "399373.XSHE", "小盘成长": "399376.XSHE", "小盘价值": "399377.XSHE",
       "沪深300成长": "000918.XSHG", "沪深300价值": "000919.XSHG", "中证红利": "000922.XSHG", "红利低波": "H30269.XSHG", "高贝塔": "H30351.XSHG", "低贝塔": "H30352.XSHG"}
BROAD = {"上证50": "000016.XSHG", "沪深300": "000300.XSHG", "中证500": "000905.XSHG", "中证1000": "000852.XSHG", "中证2000": "932000.INDX", "创业板指": "399006.XSHE", "科创50": "000688.XSHG"}
SW = [c for c in P["idx_px"].columns if str(c).startswith("801")]
day = IDX["自建"].index
pr = pd.concat([qc[[c for c in list(PUB.values()) + list(BROAD.values()) + ["000985.XSHG"] if c in qc.columns]], P["idx_px"][SW]], axis=1).loc[:day[-1]].pct_change().reindex(day)
REF = pr.sub(pr["000985.XSHG"], axis=0)
wk = lambda x: ((1 + x.fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1).where(x.notna().groupby(pd.Grouper(freq="W-FRI")).sum() > 0)  # noqa: E731
REFW = wk(REF); EX = {k: wk(D[STY].sub(D["bench"], axis=0)) for k, D in IDX.items()}


def ols_adj(y, X):
    ok = ~np.isnan(y) & ~np.isnan(X).any(axis=1); y, X = y[ok], X[ok]
    if len(y) < X.shape[1] + 24:
        return np.nan
    Z = np.column_stack([np.ones(len(y)), X]); b, *_ = np.linalg.lstsq(Z, y, rcond=None); e = y - Z @ b
    return 1 - (e.var() / y.var()) * (len(y) - 1) / (len(y) - X.shape[1] - 1)


rows = []
for g, mp in {"宽基": BROAD, "申万一级": {c: c for c in SW}, "公开风格指数": PUB}.items():
    for nm, code in mp.items():
        if code in REFW.columns and np.isfinite(REFW[code]).sum() >= 156:
            rows.append({"组": g, "指数": nm, **{k: ols_adj(REFW[code].values, v.reindex(REFW.index).values) for k, v in EX.items()}})
TSR = pd.DataFrame(rows); TSR.round(4).to_csv(OUT / "compare_index_weekly_adj_r2.csv", index=False, encoding="utf-8")
med = TSR.groupby("组", sort=False)[list(IDX)].median()
SUMM["公开指数周超额解释比例(中位数)"] = json.loads(med.round(4).to_json(force_ascii=False))

# ── 3 宏观假设 (同第十六轮) ──
sys.path.insert(0, str(HERE.parents[2] / "macro_style_framework" / "exploration"))
import macro_lib as ML  # noqa: E402

mm, short = ML.macro_monthly()
KEYS = [("m1_yoy", 1), ("m1_m2", 1), ("idle_share", 1), ("excess_liq", 1), ("excess_liq2", 1), ("pmi", -1), ("shibor3m", -1)]
HYP = [("micro", "货币活化", k, g) for k, g in KEYS] + [("big", "货币活化的反面", k, -g) for k, g in KEYS]
MAC = []
for k_, D in IDX.items():
    cal = (1 + D.loc[:"2026-06-30"]).groupby(pd.Grouper(freq="ME")).prod() - 1
    LX = np.log1p(cal[["micro", "big"]]).sub(np.log1p(cal["bench"]), axis=0)
    t_ = ML.test_pairs(HYP, LX, mm, short); t_["倒序对照"] = ML.test_pairs(HYP, pd.DataFrame(LX.values[::-1], index=LX.index, columns=LX.columns), mm, short)["verdict"].values
    t_["口径"] = k_; MAC.append(t_)
MAC = pd.concat(MAC, ignore_index=True); MAC.round(4).to_csv(OUT / "compare_macro_pairs.csv", index=False, encoding="utf-8")
SUMM["宏观成立对数"] = {f"{k}·{CN[s]}": int(((MAC["口径"] == k) & (MAC["style"] == s) & (MAC["verdict"] == "成立")).sum()) for k in IDX for s in ("micro", "big")}
SUMM["宏观倒序对照成立对数"] = {f"{k}·{CN[s]}": int(((MAC["口径"] == k) & (MAC["style"] == s) & (MAC["倒序对照"] == "成立")).sum()) for k in IDX for s in ("micro", "big")}
SUMM["表现"] = PF.round(3).to_dict("records")

# ── 图: 小微新旧相对净值、特征权重 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
fig, ax = plt.subplots(1, 2, figsize=(17, 6.2))
for k_, c, ls in (("替换前", "#9aa3ad", "--"), ("自建", "#eb6834", "-")):
    r = IDX[k_]["micro"]; p_ = PF[(PF["口径"] == k_) & (PF["风格"] == "小微")].iloc[0]
    ax[0].plot(r.index, np.exp((np.log1p(r) - np.log1p(bench)).cumsum()), color=c, ls=ls, lw=2, label=f"{k_}: 年化超额 {p_['年化超额%']:.1f}%, 信息比率 {p_['信息比率']:.2f}, 超额回撤 {p_['超额最大回撤%']:.0f}%")
ax[0].set_yscale("log"); ax[0].yaxis.set_major_locator(LogLocator(subs=(1, 1.5, 2, 3, 5, 7))); ax[0].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}")); ax[0].yaxis.set_minor_formatter(NullFormatter())
ax[0].axhline(1, color="#b9bec4", lw=0.8); ax[0].grid(alpha=0.25); ax[0].legend(frameon=False, fontsize=9.5, loc="upper left")
ax[0].set_title("小微指数相对中证全指全收益 (对数坐标)", loc="left", fontsize=12)
for cname in mc:
    ax[1].plot(w.index, w[cname].rolling(6, min_periods=1).mean(), lw=1.8, label=cname.split(":")[1])
ax[1].grid(alpha=0.25); ax[1].legend(frameon=False, fontsize=9, ncol=3, loc="upper left"); ax[1].set_ylim(0, None)
ax[1].set_title("自建后小微内各特征的权重 (6 个月平滑)", loc="left", fontsize=12)
fig.suptitle("小微去掉外部因子: 非流动性与散户交易占比改用原始数据自建", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.94)); fig.savefig(OUT / "selfbuilt_compare.png", dpi=105)
(OUT / "r17b_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print(json.dumps({k: v for k, v in SUMM.items() if k != "表现"}, ensure_ascii=False, indent=1)); print(PF.round(2).to_string(index=False)); print("DONE")
