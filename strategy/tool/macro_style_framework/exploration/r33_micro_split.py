"""r33 (SPEC.4.64): 高波低流是否挤占了基于风格的收益挖掘 (D1–D5); 拆成四个子风格 (小市值 / 低流动性 / 高波动 / 机构定价缺位) 是否站得住;
补一个规模维度的试验。不改五风格的定义; 结果不入看板。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r33_micro_split.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2] / "style_index_monitor" / "exploration"))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402
import macro_lib as ML  # noqa: E402
import r17_lib as RL  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

OUT = HERE.parents[1] / "live" / "rounds" / "r33" / "results"
OUT.mkdir(parents=True, exist_ok=True)
a = MatrixAdapter()
P = L.build_cache(); S5, _ = N.five_style(P); E = L.Engine(P)
sig, cols, univ, mv = P["sig"], P["cols"], P["univ"], P["mv"]
TS, TR = RL.cut_index(sig)
K0 = int(np.searchsorted(sig, pd.Timestamp("2010-01-01"))); KS = list(range(K0, TR))
STY = ["lvd", "micro", "valq", "growth", "nation"]; CN = {"lvd": "低波红利", "micro": "高波低流", "valq": "价值", "growth": "成长", "nation": "国家"}
SUB = {"A": "小市值", "B": "低流动性", "C": "高波动", "D": "机构定价缺位"}
DEND = P["exit"][TR - 1]; MEND = pd.Timestamp("2026-07-31")
print("样本: 信号月末", sig[K0].date(), "至", sig[TR - 1].date(), f"({len(KS)} 期)", flush=True)

# ---------------------------------------------------------------- 1. 子风格得分与指数
std = lambda raw: L._standardize(raw, univ, mv)  # noqa: E731
Z = {"size": std(-P["D"]["M1"]), "amt": std(-P["D"]["M2"]), "illiq": std(P["D"]["M6"]), "vol": std(P["D"]["L2"]), "nocov": std(P["D"]["M4"]), "retail": std(P["D"]["M8"])}


def resid_on_size(x: pd.DataFrame) -> pd.DataFrame:
    """每个月末在股票范围内, 对规模 (小市值得分) 做等权回归取残差, 再标准化。"""
    out = pd.DataFrame(np.nan, index=x.index, columns=x.columns)
    for t in range(len(x)):
        u = univ.values[t]; y = x.values[t, u]; z = Z["size"].values[t, u]; ok = ~np.isnan(y) & ~np.isnan(z)
        if ok.sum() < 100:
            continue
        b = np.polyfit(z[ok], y[ok], 1); r = np.full(u.sum(), np.nan); r[ok] = y[ok] - np.polyval(b, z[ok])
        row = np.full(x.shape[1], np.nan); row[u] = r; out.iloc[t] = row
    return std(out)


SUBS = {"A": Z["size"], "B": resid_on_size(std((Z["amt"] + Z["illiq"]) / 2)), "C": resid_on_size(Z["vol"]), "D": resid_on_size(std((Z["nocov"] + Z["retail"]) / 2))}
IDX = pd.DataFrame({SUB[k]: E.index(E.picks(v), "sqrt_mv") for k, v in SUBS.items()})
IDX["大市值"] = E.index(E.picks(-SUBS["A"]), "sqrt_mv")                                                # 事后补充: 规模的另一头 (流通市值最大的 10%)
sd = pd.read_csv(L.PROJ / "rounds" / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
day = sd.index.intersection(IDX.index); day = day[(day >= "2010-01-04") & (day <= DEND)]
ALLD = pd.concat([sd.loc[day, STY].set_axis([CN[s] for s in STY], axis=1), IDX.loc[day]], axis=1)
BIG = "大市值"
BENCH = sd.loc[day, "bench"]
EXD = ALLD.sub(BENCH, axis=0)                                                                     # 日超额 (全收益, 对中证全指全收益)
LXm = (np.log1p(ALLD).groupby(pd.Grouper(freq="ME")).sum()).sub(np.log1p(BENCH).groupby(pd.Grouper(freq="ME")).sum(), axis=0).loc[:MEND]   # 月度对数超额 (自然月, 同 r9)
cs = np.log1p(ALLD).cumsum(); cb = np.log1p(BENCH).cumsum()
HP = pd.DataFrame({sig[k]: np.expm1((cs.loc[P["exit"][k]] - cs.loc[P["entry"][k]]) - (cb.loc[P["exit"][k]] - cb.loc[P["entry"][k]])) for k in KS}).T   # 持有期超额
print("子风格指数年化超额 (相对中证全指全收益, 自然月):", (LXm.mean() * 1200).round(1).to_dict(), flush=True)
corr_sub = LXm.drop(columns=[BIG]).corr()
corr_sub.round(3).to_csv(OUT / "monthly_excess_corr.csv", encoding="utf-8")
score_corr = {}
for k, v in SUBS.items():                                                                          # 子风格得分与五个得分的截面相关 (月均)
    score_corr[SUB[k]] = {CN[s]: float(np.nanmean([np.corrcoef(v.values[t, univ.values[t]], S5[s].values[t, univ.values[t]])[0, 1] for t in KS])) for s in STY}
SC = pd.DataFrame(score_corr).T; SC.round(3).to_csv(OUT / "score_corr.csv", encoding="utf-8")
print("子风格得分与五个得分的截面相关:\n", SC.round(2).to_string(), "\n月超额相关:\n", corr_sub.round(2).to_string(), flush=True)

# ---------------------------------------------------------------- 2. 挤占的诊断
RET, W = P["ret"].values.astype(float), np.sqrt(mv.values)


def xs_adj(t, mats):
    u = univ.values[t] & ~np.isnan(RET[t]) & ~np.isnan(W[t])
    X = np.column_stack([m.values[t, u] for m in mats]); ok = ~np.isnan(X).any(axis=1)
    y, w, X = RET[t, u][ok], W[t, u][ok], X[ok]
    Zm = np.column_stack([np.ones(len(y)), X]); sw = np.sqrt(w)
    b, *_ = np.linalg.lstsq(Zm * sw[:, None], y * sw, rcond=None); e = y - Zm @ b
    yb = (w * y).sum() / w.sum(); r2 = 1 - (w * e ** 2).sum() / (w * (y - yb) ** 2).sum(); n, k = len(y), X.shape[1]
    return 1 - (1 - r2) * (n - 1) / (n - k - 1)


SETS = {"现行五风格": [S5[s] for s in STY], **{f"去掉{CN[s]}": [S5[x] for x in STY if x != s] for s in STY},
        "四个子风格 + 另四个风格": [S5[s] for s in STY if s != "micro"] + list(SUBS.values()), "五风格 + 小市值": [S5[s] for s in STY] + [SUBS["A"]]}
XSR = pd.DataFrame({nm: [xs_adj(t, m) for t in KS] for nm, m in SETS.items()}, index=sig[KS]); XSR.round(5).to_csv(OUT / "xs_adj_r2_monthly.csv", encoding="utf-8")
xsm = XSR.mean()
drop = {CN[s]: float(xsm["现行五风格"] - xsm[f"去掉{CN[s]}"]) for s in STY}; D1 = drop[CN["micro"]] / sum(max(v, 0) for v in drop.values())
print("D1 去掉一个风格后截面解释比例掉多少:", {k: round(v, 4) for k, v in drop.items()}, f"高波低流份额 {D1:.1%}", flush=True)

lab = pd.read_parquet(HERE.parents[1] / "live" / "rounds" / "r17" / "results" / "factor_style_labels_monthly.parquet")
lab = lab[lab["标签"] != "数据不足"]; lab["年"] = pd.to_datetime(lab["date"]).dt.year
D2y = lab.groupby("年")["标签"].value_counts(normalize=True).unstack().fillna(0) * 100
D2y.round(1).to_csv(OUT / "factor_label_share_by_year.csv", encoding="utf-8")
D2 = float((lab["标签"] == "高波低流").mean())
print("D2 因子标签里高波低流的占比 (全部月份):", round(D2 * 100, 1), "%; 按年:\n", D2y.round(0).to_string(), flush=True)

D3 = {}
for s in ("lvd", "valq", "growth", "nation"):
    y, x = LXm[CN[s]].values, LXm[CN["micro"]].values; ok = ~np.isnan(y) & ~np.isnan(x)
    b = np.polyfit(x[ok], y[ok], 1); D3[CN[s]] = {"系数": float(b[0]), "解释比例": float(np.corrcoef(x[ok], y[ok])[0, 1] ** 2)}
print("D3 另外四条风格指数对高波低流的回归:", D3, flush=True)

import domain_lib as DL  # noqa: E402
d = DL.build_domain_v2("全市场", DL.DOMAINS["全市场"])
bench_m = d["bench_net"]; micro_hp = HP[CN["micro"]].reindex(bench_m.index)
D4 = {}
for nm, pk in [(CN[s], d["picks"]["保留"][CN[s]]) for s in STY] + [("残差增强", d["picks"]["残差增强"])]:
    expo = [float(np.nanmean(S5["micro"].values[t, pk[t]])) for t in KS if t in pk and len(pk[t])]
    base = (d["base_net"][nm] if nm != "残差增强" else bench_m)
    enh = d["enh_net"][d["sel"]][nm] if nm != "残差增强" else d["alpha_net"][d["sel_resid"]]
    rel = (np.log1p(enh) - np.log1p(base)).reindex(micro_hp.index); ok = rel.notna() & micro_hp.notna()
    bexp = [float(np.nanmean(S5["micro"].values[t, np.argsort(np.nan_to_num(S5[[k for k, v in CN.items() if v == nm][0]].values[t], nan=-9))[-100:]])) for t in KS] if nm != "残差增强" else [0.0]
    D4[nm] = {"持仓的平均高波低流得分": float(np.mean(expo)), "基准的平均高波低流得分": float(np.mean(bexp)), "超额对高波低流的解释比例": float(np.corrcoef(rel[ok], micro_hp[ok])[0, 1] ** 2),
              "超额对高波低流的系数": float(np.polyfit(micro_hp[ok], rel[ok], 1)[0])}
print("D4 全市场域的增强组合里的高波低流:\n", pd.DataFrame(D4).T.round(3).to_string(), flush=True)

TOP = np.load(HERE.parents[1] / "live" / "rounds" / "r17" / "results" / "factor_monthly.npz")["TOP"]


def ols_adj(y, X):
    ok = ~np.isnan(y) & ~np.isnan(X).any(axis=1); y, X = y[ok], X[ok]
    if len(y) < X.shape[1] + 24:
        return np.nan
    Zm = np.column_stack([np.ones(len(y)), X]); b, *_ = np.linalg.lstsq(Zm, y, rcond=None); e = y - Zm @ b
    return 1 - (1 - (1 - e.var() / y.var())) * (len(y) - 1) / (len(y) - X.shape[1] - 1)


H5 = HP[[CN[s] for s in STY]].values; Hm = HP[[CN["micro"]]].values
d5 = [(ols_adj(TOP[f, KS].astype(float), Hm), ols_adj(TOP[f, KS].astype(float), H5)) for f in range(TOP.shape[0]) if np.isfinite(TOP[f, KS]).sum() >= 36]
d5 = np.array(d5); ratio = np.clip(d5[:, 0], 0, None) / np.where(d5[:, 1] > 0, d5[:, 1], np.nan)
D5 = {"因子数": int(len(d5)), "只用高波低流的解释比例中位": float(np.nanmedian(d5[:, 0])), "五条的解释比例中位": float(np.nanmedian(d5[:, 1])), "两者之比的中位": float(np.nanmedian(ratio))}
print("D5 因子头部收益:", {k: round(v, 3) for k, v in D5.items()}, flush=True)
FLAG = {"D1": D1 > 0.5, "D2": D2 > 0.4, "D3": any(v["解释比例"] > 0.3 for v in D3.values()), "D4": any(v["超额对高波低流的解释比例"] > 0.5 for v in D4.values()), "D5": D5["两者之比的中位"] > 0.6}

# ---------------------------------------------------------------- 3. 宏观检验
mm, short = ML.macro_monthly()
LXr = LXm.rename(columns={CN["micro"]: "micro", **{v: k for k, v in SUB.items()}})
HYP = [(s, "货币活化", k, 1) for s in ("micro", "A") for k in ("m1_yoy", "m1_m2", "idle_share", "excess_liq", "excess_liq2")]
HYP += [(s, "资金回到实体或收紧", k, -1) for s in ("micro", "A") for k in ("pmi", "shibor3m")]
HYP += [("B", "流动性溢价随资金松紧", "shibor3m", -1)] + [("B", "流动性溢价随资金松紧", k, 1) for k in ("excess_liq", "excess_liq2", "idle_share")]
HYP += [("C", "风险偏好与投机资金", k, 1) for k in ("m1_m2", "m1_yoy")] + [("C", "风险偏好与投机资金", "y10", -1)]
HYP += [("D", "居民资金入市", "hh_dep_yoy", -1), ("D", "居民资金入市", "m1_m2", 1), ("D", "居民资金入市", "hh_mlt_yoy", -1)]
LXm.round(6).to_csv(OUT / "monthly_log_excess.csv", encoding="utf-8")
LXr = LXr.rename(columns={BIG: "BIG"})
HYPB = [("BIG", "事后补充: 大市值 = 小市值的反面", k, -sg) for (st, lg, k, sg) in HYP if st == "A"]          # 事后补充, 不计入判定
MACB = ML.test_pairs(HYPB, LXr, mm, short); MACB["对照·倒序"] = ML.test_pairs(HYPB, pd.DataFrame(LXr.values[::-1], index=LXr.index, columns=LXr.columns), mm, short)["verdict"].values
MACB.round(3).to_csv(OUT / "macro_pairs_bigcap_supplement.csv", index=False, encoding="utf-8")
corr_big = LXm.corr()[BIG].drop(BIG)
print("补充·大市值: 年化超额 %.1f%%; 与各风格月超额的相关:" % (LXm[BIG].mean() * 1200), corr_big.round(2).to_dict(), "\n", MACB[["macro_name", "expect", "best_k", "best_r", "best_t", "verdict", "对照·倒序"]].round(2).to_string(), flush=True)
MAC = ML.test_pairs(HYP, LXr, mm, short)
PLA = ML.test_pairs(HYP, pd.DataFrame(LXr.values[::-1], index=LXr.index, columns=LXr.columns), mm, short)
MAC["style_name"] = MAC["style"].map({"micro": "高波低流 (现行)", **SUB}); MAC["对照·倒序"] = PLA["verdict"].values
MAC.round(3).to_csv(OUT / "macro_pairs.csv", index=False, encoding="utf-8")
print("宏观检验:\n", MAC[["style_name", "macro_name", "expect", "best_k", "best_r", "best_t", "verdict", "对照·倒序"]].round(2).to_string(), flush=True)

# ---------------------------------------------------------------- 4. 公开指数的周超额
qc = a.get_matrix("ricequant_cn_eq_index_quote_1d_close"); qc = qc.droplevel(0) if qc.index.nlevels > 1 else qc
PUB = {"国证成长": "399370.XSHE", "国证价值": "399371.XSHE", "大盘成长": "399372.XSHE", "大盘价值": "399373.XSHE", "小盘成长": "399376.XSHE", "小盘价值": "399377.XSHE",
       "沪深300成长": "000918.XSHG", "沪深300价值": "000919.XSHG", "中证红利": "000922.XSHG", "红利低波": "H30269.XSHG", "高贝塔": "H30351.XSHG", "低贝塔": "H30352.XSHG"}
BROAD = {"上证50": "000016.XSHG", "沪深300": "000300.XSHG", "中证500": "000905.XSHG", "中证1000": "000852.XSHG", "中证2000": "932000.INDX", "创业板指": "399006.XSHE", "科创50": "000688.XSHG"}
SW = [c for c in P["idx_px"].columns if str(c).startswith("801")]
pr = pd.concat([qc[[c for c in list(PUB.values()) + list(BROAD.values()) + ["000985.XSHG"] if c in qc.columns]], P["idx_px"][SW]], axis=1).loc[:DEND].pct_change().reindex(day)
REF = pr.sub(pr["000985.XSHG"], axis=0)
wk = lambda x: ((1 + x.fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1).where(x.notna().groupby(pd.Grouper(freq="W-FRI")).sum() > 0).loc[:MEND]  # noqa: E731
EXW, REFW = wk(EXD), wk(REF)
s5 = [CN[s] for s in STY]; s4 = [CN[s] for s in STY if s != "micro"]
GROUPS = {"宽基": BROAD, "申万一级": {c: c for c in SW}, "公开风格指数": PUB}
TSETS = {"现行五风格": s5, "四个子风格 + 另四个风格": s4 + list(SUB.values()), "五风格 + 小市值": s5 + [SUB["A"]],
         "补充·五风格 + 大市值": s5 + [BIG], "补充·五风格 + 低流动性": s5 + [SUB["B"]], "补充·五风格 + 大市值 + 低流动性": s5 + [BIG, SUB["B"]]}
rows = []
for g, mp in GROUPS.items():
    for nm, code in mp.items():
        if code not in REFW.columns or np.isfinite(REFW[code]).sum() < 156:
            continue
        rows.append({"组": g, "指数": nm, **{k: ols_adj(REFW[code].values, EXW[v].values) for k, v in TSETS.items()}})
TSR = pd.DataFrame(rows); TSR.round(4).to_csv(OUT / "index_weekly_adj_r2.csv", index=False, encoding="utf-8")
tsm = TSR.groupby("组", sort=False)[list(TSETS)].median()
print("公开指数周超额的调整后解释比例 (中位数):\n", tsm.round(3).to_string(), "\n大盘成长三只:\n", TSR[TSR["指数"].isin(["国证成长", "大盘成长", "沪深300成长"])].round(3).to_string(), flush=True)

# ---------------------------------------------------------------- 5. 判定
others = [CN[s] for s in ("lvd", "valq", "growth", "nation")]
stand = {}
for k, nm in SUB.items():
    peers = [x for x in list(SUB.values()) + others if x != nm]
    mx = float(corr_sub.loc[nm, peers].abs().max())
    mac = MAC[MAC["style"] == k]; n_hit = int((mac["verdict"] == "成立").sum()); n_pla = int((mac["对照·倒序"] == "成立").sum())
    stand[nm] = {"与其他风格月超额相关的最大绝对值": mx, "最相关的是": str(corr_sub.loc[nm, peers].abs().idxmax()), "独立": mx <= 0.7, "成立的假设": n_hit, "倒序对照成立": n_pla,
                 "有宏观支撑": n_hit >= 1 and n_hit > n_pla, "站得住": (mx <= 0.7) and n_hit >= 1 and n_hit > n_pla}
ST = pd.DataFrame(stand).T; ST.to_csv(OUT / "substyle_verdict.csv", encoding="utf-8")
passed = [nm for nm, v in stand.items() if v["站得住"]]
key = {v: k for k, v in SUB.items()}; PS = "站得住的子风格 + 另四个风格"                       # 登记的判定: 只换上站得住的子风格
XSR[PS] = [xs_adj(t, [S5[s] for s in STY if s != "micro"] + [SUBS[key[nm]] for nm in passed]) for t in KS]
XSR["补充·五风格 + 低流动性"] = [xs_adj(t, [S5[s] for s in STY] + [SUBS["B"]]) for t in KS]
XSR.round(5).to_csv(OUT / "xs_adj_r2_monthly.csv", encoding="utf-8"); xsm = XSR.mean()
for g, mp in GROUPS.items():
    for nm, code in mp.items():
        m_ = (TSR["组"] == g) & (TSR["指数"] == nm)
        if m_.any():
            TSR.loc[m_, PS] = ols_adj(REFW[code].values, EXW[s4 + passed].values)
TSR.round(4).to_csv(OUT / "index_weekly_adj_r2.csv", index=False, encoding="utf-8"); tsm = TSR.groupby("组", sort=False)[[*TSETS, PS]].median()
print("截面 (月均):", xsm.round(4).to_dict(), "\n周超额 (中位):\n", tsm.round(3).to_string(), "\n大盘成长三只:\n", TSR[TSR["指数"].isin(["国证成长", "大盘成长", "沪深300成长"])].round(3).to_string(), flush=True)
xs_gain = float(xsm[PS] - xsm["现行五风格"])
ts_drop = {g: float(tsm.at[g, PS] - tsm.at[g, "现行五风格"]) for g in tsm.index}
split_ok = (len(passed) >= 2) and xs_gain >= 0 and all(v >= -0.02 for v in ts_drop.values())
print("子风格的判定:\n", ST.to_string(), "\n站得住的:", passed, "| 截面增量", round(xs_gain, 4), "| 周超额变化", {k: round(v, 3) for k, v in ts_drop.items()}, "| 建议拆分:", split_ok, flush=True)
SUMM = {"样本": f"{sig[K0].date()} 至 {sig[TR - 1].date()} ({len(KS)} 期)", "子风格年化超额%": (LXm.mean() * 1200).round(2).to_dict(),
        "D1": {"去掉一个风格后掉的": drop, "高波低流份额": D1}, "D2": {"高波低流占比": D2}, "D3": D3, "D4": D4, "D5": D5, "严重标记": FLAG,
        "截面调整后解释比例(月均)": xsm.round(5).to_dict(), "周超额解释比例(中位)": json.loads(tsm.round(4).reset_index().to_json(orient="records", force_ascii=False)),
        "子风格判定": stand, "站得住的": passed, "建议拆分": split_ok, "截面增量": xs_gain, "周超额变化": ts_drop,
        "补充·大市值": {"年化超额%": float(LXm[BIG].mean() * 1200), "相关": corr_big.round(3).to_dict(), "宏观成立": int((MACB["verdict"] == "成立").sum()), "倒序对照成立": int((MACB["对照·倒序"] == "成立").sum())}, "宏观": json.loads(MAC[["style_name", "macro_name", "expect", "best_k", "best_r", "best_t", "verdict", "对照·倒序"]].to_json(orient="records", force_ascii=False))}
(OUT / "r33_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=lambda o: bool(o) if isinstance(o, np.bool_) else float(o)), encoding="utf-8")

# ---------------------------------------------------------------- 6. 图
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
TXT = FuncFormatter(lambda v, _: f"{v:g}")                                                        # Hiragino 没有 U+2212, 负号用普通减号
COL = {"低波红利": "#2a78d6", "高波低流": "#eb6834", "价值": "#1baf7a", "成长": "#eda100", "国家": "#8a5cd6", "小市值": "#c0392b", "低流动性": "#7f8c8d", "高波动": "#e67e22", "机构定价缺位": "#16a085"}
fig, axes = plt.subplots(2, 2, figsize=(22, 13))
ax = axes[0, 0]; nav = np.exp(LXm.cumsum())
for c in [CN["micro"]] + list(SUB.values()):
    ax.plot(nav.index, nav[c], color=COL[c], lw=2.6 if c == CN["micro"] else 1.7, label=f"{c}  年化超额 {LXm[c].mean() * 1200:.1f}%")
ax.set_yscale("log"); ax.yaxis.set_major_formatter(TXT); ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: "")); ax.grid(alpha=0.25, which="both"); ax.legend(frameon=False, fontsize=10.5)
ax.set_title("高波低流与四个子风格: 相对中证全指全收益的净值 (对数坐标)", loc="left", fontsize=12.5)
ax = axes[0, 1]; cm = corr_sub.loc[[CN["micro"]] + list(SUB.values()) + others, [CN["micro"]] + list(SUB.values()) + others]
ax.imshow(cm.values, cmap="RdBu_r", vmin=-1, vmax=1); ax.set_xticks(range(len(cm))); ax.set_yticks(range(len(cm)))
ax.set_xticklabels(cm.columns, rotation=40, fontsize=10.5); ax.set_yticklabels(cm.index, fontsize=10.5)
for i in range(len(cm)):
    for j in range(len(cm)):
        ax.text(j, i, f"{cm.values[i, j]:.2f}", ha="center", va="center", fontsize=9, color="white" if abs(cm.values[i, j]) > 0.6 else "#222")
ax.set_title("月超额两两相关 (子风格是否独立: 门槛 0.7)", loc="left", fontsize=12.5)
ax = axes[1, 0]; dd = pd.Series(drop).sort_values()
ax.barh(dd.index, dd.values, color=[COL[c] for c in dd.index]); [ax.text(v, i, f" {v:.4f}", va="center", fontsize=10) for i, v in enumerate(dd.values)]
ax.set_title(f"去掉一个风格, 个股截面的调整后解释比例掉多少 (高波低流占 {D1:.0%})", loc="left", fontsize=12.5); ax.grid(alpha=0.25, axis="x")
ax = axes[1, 1]; sh = D2y[[c for c in ["高波低流", "成长", "低波红利", "价值", "国家", "残差型"] if c in D2y.columns]]
bottom = np.zeros(len(sh))
for c in sh.columns:
    ax.bar(sh.index, sh[c], bottom=bottom, color=COL.get(c, "#bbbbbb"), label=c); bottom += sh[c].values
ax.legend(frameon=False, fontsize=10, ncol=3, loc="upper left"); ax.set_ylim(0, 100); ax.grid(alpha=0.2, axis="y")
ax.set_title("因子滚动标签: 各风格为主导的因子占比 % (按年)", loc="left", fontsize=12.5)
fig.suptitle("高波低流: 是否挤占其他风格, 拆成四个子风格的样子", fontsize=16, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "r33_micro_split.png", dpi=90); plt.close(fig)
print("DONE")
