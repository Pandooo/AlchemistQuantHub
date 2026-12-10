"""r32 (SPEC.4.62): 我们的五风格 对 内部常用风格 —— 解释能力 (E1–E4) 与对市场风格状态的确认度 (C1–C4)。
内部风格: mkt_cn_eq_stock_stylelabel_1m_ootv_long (个股打分, 8 个标签 × 相关窗口 6 / 12 / 36) 与 mkt_cn_eq_index_styleindex_1d_close (8 个指数)。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r32_internal_style_compare.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fund_lib as FL  # noqa: E402
import r17_lib as RL  # noqa: E402
from fund_lib import C, PL, sig, style_weights  # noqa: E402
from r17_lib import CN, STY  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

OUT = PL.ROUNDS / "r32" / "results"
OUT.mkdir(parents=True, exist_ok=True)
a = MatrixAdapter()
TS, TR = RL.cut_index(sig)
K0 = int(np.searchsorted(sig, pd.Timestamp("2010-01-01")))                            # 第一个信号月末 2010-01
KS = list(range(K0, TR))                                                             # 已走完的持有期 2010-01 … 2026-06
END = RL.CUT
H2 = RL.H2
LAB = ["价值", "低估值", "高估值", "成长", "动量", "反转", "大盘", "小盘"]
BMK = {"价值": "VALUE", "低估值": "LOWPB", "高估值": "HIGHPB", "成长": "GROWTH", "动量": "MOMENTUM", "反转": "REVERSAL", "大盘": "000300.XSHG", "小盘": "000852.XSHG"}
SN = [CN[s] for s in STY]
WINS = (6, 12, 36)
SCORES = ("score_total", "score_mkt", "score_factor")
TIE_R2, TIE_P = 0.02, 0.03
print("样本: 信号月末", sig[K0].date(), "至", sig[TR - 1].date(), f"({len(KS)} 期)", flush=True)

# ---------------------------------------------------------------- 0. 数据
# 内部打分 → (窗口, 分项) → 标签 → 月 × 股票 的阵, 对齐到我们的股票轴与信号月末
pos = {c: i for i, c in enumerate(C.cols)}
sym_map = lambda s: s.replace(".SH", ".XSHG").replace(".SZ", ".XSHE").replace(".BJ", ".BJSE")  # noqa: E731
mpos = {p: k for k, p in enumerate(pd.PeriodIndex(sig, freq="M"))}
LF = a.load_frame("mkt_cn_eq_stock_stylelabel_1m_ootv_long", columns=["symbol", "label", "n_length", *SCORES]).reset_index()
LF = LF[LF["n_length"].isin(WINS)]
LF["k"] = pd.PeriodIndex(LF["biz_date"], freq="M").map(mpos)
LF["j"] = LF["symbol"].astype(str).map(sym_map).map(pos)
cov_all = LF[LF["k"].notna()].groupby("k")["symbol"].nunique()
LF = LF[LF["k"].notna() & LF["j"].notna()]
print(f"内部打分: {len(LF):,} 行能对上我们的股票轴; 平均每月 {LF.groupby('k')['symbol'].nunique().mean():.0f} 只 (原始 {cov_all.mean():.0f} 只)", flush=True)
INT = {}
for w in WINS:
    sub = LF[LF["n_length"] == w]
    for sc in SCORES:
        A = np.full((len(LAB), C.T, C.n), np.nan, dtype=np.float32)
        for li, lb in enumerate(LAB):
            q = sub[sub["label"] == lb]
            A[li, q["k"].astype(int).values, q["j"].astype(int).values] = q[sc].values
        INT[(w, sc)] = A
del LF
OURS = np.stack([np.nan_to_num(C.S5[s].values.astype(np.float32)) for s in STY])           # 同既有做法: 缺失按 0 (中性)
RET, MV, U = C.RET, C.MV, C.U
with np.errstate(divide="ignore", invalid="ignore"):
    LNMV = np.where(MV > 0, np.log(MV), np.nan).astype(np.float32)[None]                           # 补充对照用: 对数流通市值

# 日收益: 我们的五条风格指数 (全收益) 与中证全指全收益; 内部 8 个指数; 公开指数
DEND = C.P["exit"][TR - 1]                                                                          # 最后一个持有期的结束日 (2026-08-03)
sd = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True).loc[:DEND]
ix = a.get_matrix("mkt_cn_eq_index_styleindex_1d_close"); ix = ix.droplevel(0) if ix.index.nlevels > 1 else ix
ir = ix.loc[:DEND].pct_change()
qc = a.get_matrix("ricequant_cn_eq_index_quote_1d_close"); qc = qc.droplevel(0) if qc.index.nlevels > 1 else qc
PUB = {"国证成长": "399370.XSHE", "国证价值": "399371.XSHE", "大盘成长": "399372.XSHE", "大盘价值": "399373.XSHE", "小盘成长": "399376.XSHE", "小盘价值": "399377.XSHE",
       "沪深300成长": "000918.XSHG", "沪深300价值": "000919.XSHG", "中证红利": "000922.XSHG", "红利低波": "H30269.XSHG", "高贝塔": "H30351.XSHG", "低贝塔": "H30352.XSHG"}
BROAD = {"上证50": "000016.XSHG", "沪深300": "000300.XSHG", "中证500": "000905.XSHG", "中证1000": "000852.XSHG", "中证2000": "932000.INDX", "创业板指": "399006.XSHE", "科创50": "000688.XSHG"}
SW = {c: c for c in C.P["idx_px"].columns if str(c).startswith("801")}
need = list(PUB.values()) + list(BROAD.values()) + ["000985.XSHG"]
qc = qc[[c for c in need if c in qc.columns]].loc[:DEND]
pr = pd.concat([qc, C.P["idx_px"][list(SW)].loc[:DEND]], axis=1).pct_change()
pr = pr.loc[pr.index >= "2010-01-04"]
day = sd.index.intersection(ir.index).intersection(pr.index)
OUR_D = sd.loc[day, STY].sub(sd.loc[day, "bench"], axis=0).set_axis(SN, axis=1)                  # 全收益 − 中证全指全收益
INT_D = pd.DataFrame(index=day)
for lb, code in BMK.items():
    if code in ("000300.XSHG", "000852.XSHG"):                                                     # 价格指数 − 中证全指价格指数
        INT_D[lb] = ir.loc[day, code] - pr.loc[day, "000985.XSHG"]
    else:                                                                                           # 全收益 − 中证全指全收益
        INT_D[lb] = ir.loc[day, code] - sd.loc[day, "bench"]
REF_D = pr.loc[day].sub(pr.loc[day, "000985.XSHG"], axis=0)                                         # 被解释的公开指数: 价格 − 中证全指价格
wk = lambda d: ((1 + d.fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1).where(d.notna().groupby(pd.Grouper(freq="W-FRI")).sum() > 0)  # noqa: E731
OUR_W, INT_W, REF_W = wk(OUR_D), wk(INT_D), wk(REF_D)
OUR_W, INT_W, REF_W = (x.loc[(x.index >= "2010-01-08") & (x.index <= END)] for x in (OUR_W, INT_W, REF_W))
ent, ext = C.P["entry"], C.P["exit"]


def hp(d: pd.DataFrame) -> pd.DataFrame:                                                            # 持有期 (月末次日收盘 → 再下月首日收盘) 的超额
    lr = np.log1p(d.fillna(0)); cs = lr.cumsum()
    rows = {}
    for k in KS:
        e0, e1 = cs.index.searchsorted(ent[k], side="right") - 1, cs.index.searchsorted(ext[k], side="right") - 1
        rows[sig[k]] = np.expm1(cs.iloc[e1].values - cs.iloc[e0].values)
    return pd.DataFrame(rows, index=d.columns).T


OUR_M, INT_M = hp(OUR_D), hp(INT_D)
print("日 / 周 / 月序列准备好:", len(day), "天,", len(OUR_W), "周,", len(OUR_M), "月", flush=True)


def adj(r2, n, k):
    return 1 - (1 - r2) * (n - 1) / (n - k - 1) if n - k - 1 > 0 else np.nan


def ols_adj(y, X):
    ok = ~np.isnan(y) & ~np.isnan(X).any(axis=1); y, X = y[ok], X[ok]
    if len(y) < X.shape[1] + 20:
        return np.nan
    Z = np.column_stack([np.ones(len(y)), X]); b, *_ = np.linalg.lstsq(Z, y, rcond=None); e = y - Z @ b
    return adj(1 - e.var() / y.var(), len(y), X.shape[1])


def verdict(ours, theirs, tie, higher_better=True):
    d = (ours - theirs) if higher_better else (theirs - ours)
    return "平" if (np.isnan(d) or abs(d) < tie) else ("我们" if d > 0 else "内部")


# ---------------------------------------------------------------- E1 个股收益的截面
def xs(t, mats, common):
    idx = np.flatnonzero(common[t]); y = RET[t, idx]; w = np.sqrt(MV[t, idx])
    X = np.column_stack([m[:, t, idx].T for m in mats]); k = X.shape[1]
    Z = np.column_stack([np.ones(len(idx)), X]) * np.sqrt(w)[:, None]; yw = y * np.sqrt(w)
    b, *_ = np.linalg.lstsq(Z, yw, rcond=None); e = y - np.column_stack([np.ones(len(idx)), X]) @ b
    ybar = (w * y).sum() / w.sum(); r2 = 1 - (w * e ** 2).sum() / (w * (y - ybar) ** 2).sum()
    return adj(r2, len(idx), k)


e1 = []
for w in WINS:
    has = ~np.isnan(INT[(w, "score_total")]).any(axis=0)
    common = U & has & ~np.isnan(RET) & (MV > 0)
    common &= ~np.isnan(LNMV[0])
    for t in KS:
        if common[t].sum() < 300:
            continue
        rec = {"窗口": w, "月": sig[t], "股票数": int(common[t].sum()), "我们": xs(t, [OURS], common)}
        for sc in SCORES:
            Ai = np.nan_to_num(INT[(w, sc)], nan=0.1)
            rec[f"内部·{sc}"] = xs(t, [Ai], common)
        Ai = np.nan_to_num(INT[(w, "score_total")], nan=0.1)
        rec["两套合并"] = xs(t, [OURS, Ai], common)
        rec["补充·内部去掉大盘小盘"] = xs(t, [Ai[:6]], common)                                         # 事后补充 (SPEC.4.63): 拆开规模的作用
        rec["补充·我们加对数市值"] = xs(t, [OURS, LNMV], common)
        e1.append(rec)
E1 = pd.DataFrame(e1); E1.to_csv(OUT / "e1_cross_section_monthly.csv", index=False, encoding="utf-8")
e1s = E1.groupby("窗口")[["我们", "内部·score_total", "内部·score_mkt", "内部·score_factor", "两套合并", "补充·内部去掉大盘小盘", "补充·我们加对数市值", "股票数"]].mean()
W1 = int(e1s["内部·score_total"].idxmax())
print("E1 截面调整后解释比例 (月均):\n", e1s.round(4).to_string(), "\n对内部最有利的窗口:", W1, flush=True)
e1b = E1[E1["窗口"] == W1]
E1R = {"我们": float(e1b["我们"].mean()), "内部": float(e1b["内部·score_total"].mean()), "内部·基本面分": float(e1b["内部·score_factor"].mean()),
       "内部·相关性分": float(e1b["内部·score_mkt"].mean()), "两套合并": float(e1b["两套合并"].mean()),
       "我们较高的月份%": float((e1b["我们"] > e1b["内部·score_total"]).mean() * 100),
       "前段·我们": float(e1b.loc[e1b["月"] < H2, "我们"].mean()), "前段·内部": float(e1b.loc[e1b["月"] < H2, "内部·score_total"].mean()),
       "后段·我们": float(e1b.loc[e1b["月"] >= H2, "我们"].mean()), "后段·内部": float(e1b.loc[e1b["月"] >= H2, "内部·score_total"].mean()),
       "窗口": W1, "平均股票数": float(e1b["股票数"].mean()),
       "补充·内部去掉大盘小盘": float(e1b["补充·内部去掉大盘小盘"].mean()), "补充·我们加对数市值": float(e1b["补充·我们加对数市值"].mean())}
E1R |= {"内部在我们之上的增量": E1R["两套合并"] - E1R["我们"], "我们在内部之上的增量": E1R["两套合并"] - E1R["内部"], "判定": verdict(E1R["我们"], E1R["内部"], TIE_R2)}

# ---------------------------------------------------------------- E2 公开指数的时序 (周超额)
groups = {"宽基": {k: v for k, v in BROAD.items()}, "申万一级": {f"申万 {c}": c for c in SW}, "公开风格指数": PUB}
e2 = []
for g, mp in groups.items():
    for nm, code in mp.items():
        if code not in REF_W.columns:
            continue
        y = REF_W[code].values
        if np.isfinite(y).sum() < 156:
            continue
        r = {"组": g, "指数": nm, "代码": code, "周数": int(np.isfinite(y).sum()),
             "我们": ols_adj(y, OUR_W.values), "内部": ols_adj(y, INT_W.values), "两套合并": ols_adj(y, np.column_stack([OUR_W.values, INT_W.values])),
             "内部·去掉沪深300与中证1000": ols_adj(y, INT_W.drop(columns=["大盘", "小盘"]).values),
             "补充·我们加两只规模指数": ols_adj(y, np.column_stack([OUR_W.values, INT_W[["大盘", "小盘"]].values]))}
        e2.append(r)
E2 = pd.DataFrame(e2); E2.round(4).to_csv(OUT / "e2_index_timeseries.csv", index=False, encoding="utf-8")
e2s = E2.groupby("组", sort=False)[["我们", "内部", "内部·去掉沪深300与中证1000", "补充·我们加两只规模指数", "两套合并"]].median()
print("E2 公开指数周超额的调整后解释比例 (中位数):\n", e2s.round(3).to_string(), flush=True)
vs = {g: verdict(e2s.at[g, "我们"], e2s.at[g, "内部"], TIE_R2) for g in e2s.index}
E2R = {"中位数": json.loads(e2s.round(4).reset_index().to_json(orient="records", force_ascii=False)), "各组": vs,
       "宽基·内部去掉两只规模指数": float(e2s.at["宽基", "内部·去掉沪深300与中证1000"]),
       "判定": max(set(vs.values()), key=list(vs.values()).count) if len(set(vs.values())) < 3 else "平"}

# ---------------------------------------------------------------- E3 主动基金
w0 = pd.Timestamp("2021-07-30")
alive = FL.span.index[(FL.span["min"] <= w0) & (FL.span["max"] >= END)]
wkx = FL.wkx; win = (wkx.index > w0) & (wkx.index <= END)
Xo = np.column_stack([FL.wkx[[CN[s] for s in STY] + ["中证全指", "现金"]].values])[win]
mkt_w = FL.wkx["中证全指"].values[win]
IW = wk(pd.DataFrame({lb: ir.loc[day, code] for lb, code in BMK.items()}))                         # 内部 8 个指数自身的周收益
IW = IW.reindex(wkx.index[win])
Xi = np.column_stack([IW.values, mkt_w, np.zeros(win.sum())])
e3 = []
for f in alive:
    if f not in FL.GWK.columns:
        continue
    y = FL.GWK[f].values[win]
    if np.isfinite(y).sum() < 200:
        continue
    wo, r2o = style_weights(y, Xo); wi, r2i = style_weights(y, Xi)
    if wo is None or wi is None:
        continue
    n_ = int((np.isfinite(y) & ~np.isnan(Xo).any(axis=1) & ~np.isnan(Xi).any(axis=1)).sum())
    e3.append({"基金": f, "周数": n_, "我们·约束": r2o, "内部·约束": r2i, "我们·约束·调整后": adj(r2o, n_, Xo.shape[1] - 1), "内部·约束·调整后": adj(r2i, n_, Xi.shape[1] - 1),
               "我们·无约束": ols_adj(y, Xo[:, :-1]), "内部·无约束": ols_adj(y, Xi[:, :-1])})
E3 = pd.DataFrame(e3); E3.round(4).to_csv(OUT / "e3_funds.csv", index=False, encoding="utf-8")
e3m = E3.drop(columns=["基金", "周数"]).median()
print(f"E3 主动基金 {len(E3)} 只 (近 5 年周收益) 解释比例中位数:\n", e3m.round(3).to_string(), "\n我们更高的基金占比 (约束·调整后):", round(float((E3["我们·约束·调整后"] > E3["内部·约束·调整后"]).mean() * 100), 1), flush=True)
E3R = {"基金数": int(len(E3)), "中位数": e3m.round(4).to_dict(), "我们更高的基金%": float((E3["我们·约束·调整后"] > E3["内部·约束·调整后"]).mean() * 100),
       "判定": verdict(e3m["我们·约束·调整后"], e3m["内部·约束·调整后"], TIE_R2)}

# ---------------------------------------------------------------- E4 因子
FM = np.load(PL.ROUNDS / "r17" / "results" / "factor_monthly.npz"); TOP = FM["TOP"]
yo = OUR_M.values; yi = INT_M.values
e4 = []
for fi in range(TOP.shape[0]):
    y = TOP[fi, KS].astype(float)
    if np.isfinite(y).sum() < 36:
        continue
    e4.append({"因子": fi, "月数": int(np.isfinite(y).sum()), "我们": ols_adj(y, yo), "内部": ols_adj(y, yi), "两套合并": ols_adj(y, np.column_stack([yo, yi]))})
E4 = pd.DataFrame(e4); E4.round(4).to_csv(OUT / "e4_factors.csv", index=False, encoding="utf-8")
e4m = E4[["我们", "内部", "两套合并"]].median()
print(f"E4 因子 {len(E4)} 个, 头部月超额的调整后解释比例中位数:\n", e4m.round(3).to_string(), flush=True)
E4R = {"因子数": int(len(E4)), "中位数": e4m.round(4).to_dict(), "我们更高的因子%": float((E4["我们"] > E4["内部"]).mean() * 100), "判定": verdict(e4m["我们"], e4m["内部"], TIE_R2)}

# ---------------------------------------------------------------- C1 样本外确认公开风格指数的周超额
c1 = []
L = 104
for nm, code in PUB.items():
    if code not in REF_W.columns:
        continue
    y = REF_W[code].values
    for tag, X in (("我们", OUR_W.values), ("内部", INT_W.values), ("补充·内部去掉大盘小盘", INT_W.drop(columns=["大盘", "小盘"]).values),
                   ("补充·我们加两只规模指数", np.column_stack([OUR_W.values, INT_W[["大盘", "小盘"]].values]))):
        yh, yy = [], []
        for i in range(L, len(y)):
            ys, Xs = y[i - L:i], X[i - L:i]; ok = np.isfinite(ys) & np.isfinite(Xs).all(axis=1)
            if ok.sum() < 80 or not (np.isfinite(y[i]) and np.isfinite(X[i]).all()):
                continue
            Z = np.column_stack([np.ones(ok.sum()), Xs[ok]]); b, *_ = np.linalg.lstsq(Z, ys[ok], rcond=None)
            yh.append(b[0] + X[i] @ b[1:]); yy.append(y[i])
        yh, yy = np.array(yh), np.array(yy)
        c1.append({"指数": nm, "体系": tag, "周数": len(yy), "样本外解释比例": 1 - ((yy - yh) ** 2).sum() / ((yy - yy.mean()) ** 2).sum(), "方向一致%": float((np.sign(yh) == np.sign(yy)).mean() * 100)})
C1T = pd.DataFrame(c1); C1T.round(4).to_csv(OUT / "c1_oos_public_style.csv", index=False, encoding="utf-8")
c1p = C1T[C1T["体系"].isin(["我们", "内部"])].pivot_table(index="指数", columns="体系", values=["样本外解释比例", "方向一致%"])
c1m = C1T.groupby("体系")[["样本外解释比例", "方向一致%"]].median()
print("C1 公开风格指数的样本外复现 (中位数):\n", c1m.round(3).to_string(), flush=True)
v1 = [verdict(c1m.at["我们", "样本外解释比例"], c1m.at["内部", "样本外解释比例"], TIE_R2), verdict(c1m.at["我们", "方向一致%"] / 100, c1m.at["内部", "方向一致%"] / 100, TIE_P)]

# ---------------------------------------------------------------- C2 状态是否持续
def persist(M: pd.DataFrame) -> dict:
    lx = np.log1p(M); ar = float(np.nanmean([lx[c].autocorr(1) for c in lx.columns]))
    ic, hit = [], []
    for i in range(13, len(lx)):
        past = lx.iloc[i - 13:i - 1].sum(); nxt = lx.iloc[i]
        ok = past.notna() & nxt.notna()
        if ok.sum() < 4:
            continue
        ic.append(spearmanr(past[ok], nxt[ok]).correlation); top = past[ok].idxmax(); hit.append(nxt[top] > nxt[ok].median())
    return {"月超额一阶自相关(均值)": ar, "过去12个月排名对下月的秩相关": float(np.nanmean(ic)), "秩相关为正的月份%": float(np.mean(np.array(ic) > 0) * 100), "最强风格下月仍居上半区%": float(np.mean(hit) * 100)}


C2O, C2I = persist(OUR_M), persist(INT_M)
print("C2 持续性:\n", pd.DataFrame({"我们": C2O, "内部": C2I}).round(3).to_string(), flush=True)
v2 = [verdict(C2O[k] / (100 if "%" in k else 1), C2I[k] / (100 if "%" in k else 1), TIE_P) for k in ("月超额一阶自相关(均值)", "过去12个月排名对下月的秩相关", "最强风格下月仍居上半区%")]


# ---------------------------------------------------------------- C3 风格之间是否重复
def redund(M: pd.DataFrame) -> dict:
    Cm = M.corr().values; iu = np.triu_indices(len(Cm), 1); ev = np.clip(np.linalg.eigvalsh(Cm), 0, None)
    neff = ev.sum() ** 2 / (ev ** 2).sum()
    return {"两两相关绝对值均值": float(np.abs(Cm[iu]).mean()), "两两相关绝对值最大": float(np.abs(Cm[iu]).max()), "有效个数": float(neff), "风格个数": len(Cm), "有效个数÷风格个数": float(neff / len(Cm))}


C3O, C3I = redund(OUR_M), redund(INT_M)
print("C3 重复程度:\n", pd.DataFrame({"我们": C3O, "内部": C3I}).round(3).to_string(), flush=True)
INT_M.corr().round(3).to_csv(OUT / "c3_internal_corr.csv", encoding="utf-8"); OUR_M.corr().round(3).to_csv(OUT / "c3_ours_corr.csv", encoding="utf-8")
v3 = [verdict(C3O["有效个数÷风格个数"], C3I["有效个数÷风格个数"], TIE_P)]


# ---------------------------------------------------------------- C4 个股归属是否稳定明确
def stability(mats: np.ndarray, common: np.ndarray) -> dict:
    out = {}
    for lag in (1, 12):
        v = []
        for t in KS:
            if t - lag < 0:
                continue
            ok = common[t] & common[t - lag]
            if ok.sum() < 300:
                continue
            v.append(np.nanmean([spearmanr(mats[s, t, ok], mats[s, t - lag, ok]).correlation for s in range(mats.shape[0])]))
        out[f"得分秩自相关·隔{lag}个月"] = float(np.nanmean(v))
    uq, same, same_u = [], [], []
    for t in KS:
        if t - 12 < 0:
            continue
        ok = common[t] & common[t - 12]
        if ok.sum() < 300:
            continue
        a1, a0 = mats[:, t, ok], mats[:, t - 12, ok]
        m1, m0 = a1.max(axis=0), a0.max(axis=0)
        u1, u0 = (a1 == m1).sum(axis=0) == 1, (a0 == m0).sum(axis=0) == 1
        d1, d0 = a1.argmax(axis=0), a0.argmax(axis=0)
        uq.append(u1.mean()); same.append((u1 & u0 & (d1 == d0)).mean()); same_u.append((d1 == d0)[u1 & u0].mean() if (u1 & u0).any() else np.nan)
    out |= {"主导风格唯一的股票%": float(np.mean(uq) * 100), "主导风格12个月后不变%(不唯一记为变)": float(np.mean(same) * 100), "主导风格12个月后不变%(两期都唯一的股票里)": float(np.nanmean(same_u) * 100)}
    return out


has = ~np.isnan(INT[(W1, "score_total")]).any(axis=0); common = U & has
C4O = stability(OURS, common)
C4I = stability(np.nan_to_num(INT[(W1, "score_total")], nan=0.1), common)
C4F = stability(np.nan_to_num(INT[(W1, "score_factor")], nan=0.1), common)
print("C4 个股归属的稳定性:\n", pd.DataFrame({"我们": C4O, "内部·总分": C4I, "内部·基本面分": C4F}).round(3).to_string(), flush=True)
v4 = [verdict(C4O[k] / (100 if "%" in k else 1), C4I[k] / (100 if "%" in k else 1), TIE_P) for k in ("得分秩自相关·隔1个月", "得分秩自相关·隔12个月", "主导风格12个月后不变%(不唯一记为变)")]


def vote(vs):
    o, i = vs.count("我们"), vs.count("内部")
    return "我们" if o > i else ("内部" if i > o else "平")


C1R = {"中位数": json.loads(c1m.round(4).reset_index().to_json(orient="records", force_ascii=False)), "两项": v1, "判定": vote(v1)}
C2R = {"我们": C2O, "内部": C2I, "三项": v2, "判定": vote(v2)}
C3R = {"我们": C3O, "内部": C3I, "判定": v3[0]}
C4R = {"我们": C4O, "内部·总分": C4I, "内部·基本面分": C4F, "三项": v4, "判定": vote(v4)}
EXPL = [E1R["判定"], E2R["判定"], E3R["判定"], E4R["判定"]]; CONF = [C1R["判定"], C2R["判定"], C3R["判定"], C4R["判定"]]
SUMM = {"样本": f"{sig[K0].date()} 至 {sig[TR - 1].date()} ({len(KS)} 期)", "E1": E1R, "E1按窗口": json.loads(e1s.round(4).reset_index().to_json(orient="records", force_ascii=False)),
        "E2": E2R, "E3": E3R, "E4": E4R, "C1": C1R, "C2": C2R, "C3": C3R, "C4": C4R,
        "解释能力": {"各项": EXPL, "结论": vote(EXPL)}, "确认度": {"各项": CONF, "结论": vote(CONF)}}
(OUT / "r32_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print("解释能力:", EXPL, "→", vote(EXPL), "| 确认度:", CONF, "→", vote(CONF), flush=True)

# ---------------------------------------------------------------- 图
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
from matplotlib.ticker import FuncFormatter  # noqa: E402
TXT = FuncFormatter(lambda v, _: f"{v:g}".replace("-", "−"))
CO, CI, CB = "#eb6834", "#2a78d6", "#9aa1a9"
fig, axes = plt.subplots(2, 2, figsize=(22, 13))
ax = axes[0, 0]; s = e1b.set_index("月")[["我们", "内部·score_total", "内部·score_factor"]].rolling(12).mean()
ax.plot(s.index, s["我们"], color=CO, lw=2.4, label=f"我们的五风格 (均值 {E1R['我们']:.3f})"); ax.plot(s.index, s["内部·score_total"], color=CI, lw=2.0, label=f"内部 · 总分 (均值 {E1R['内部']:.3f})")
ax.plot(s.index, s["内部·score_factor"], color=CI, lw=1.4, ls="--", label=f"内部 · 只用基本面分 (均值 {E1R['内部·基本面分']:.3f})")
ax.set_title(f"个股收益的截面: 调整后解释比例, 滚动 12 个月均值 (内部取相关窗口 {W1} 个月)", loc="left", fontsize=12.5); ax.legend(frameon=False, fontsize=10.5); ax.grid(alpha=0.25)
ax = axes[0, 1]; g = E2.groupby("组", sort=False)[["我们", "内部"]].median(); xg = np.arange(len(g))
ax.bar(xg - 0.18, g["我们"], 0.36, color=CO, label="我们的五风格"); ax.bar(xg + 0.18, g["内部"], 0.36, color=CI, label="内部 8 个")
for i, (o, n_) in enumerate(zip(g["我们"], g["内部"])):
    ax.text(i - 0.18, o + 0.01, f"{o:.2f}", ha="center", fontsize=10); ax.text(i + 0.18, n_ + 0.01, f"{n_:.2f}", ha="center", fontsize=10)
ax.set_xticks(xg); ax.set_xticklabels(g.index, fontsize=11.5); ax.set_title("公开指数相对中证全指的周超额: 调整后解释比例 (中位数)", loc="left", fontsize=12.5); ax.legend(frameon=False); ax.grid(alpha=0.25, axis="y")
ax = axes[1, 0]; bins = np.linspace(0, 1, 41)
ax.hist(E3["我们·约束·调整后"].dropna(), bins=bins, color=CO, alpha=0.6, label=f"我们 (中位 {e3m['我们·约束·调整后']:.2f})"); ax.hist(E3["内部·约束·调整后"].dropna(), bins=bins, color=CI, alpha=0.6, label=f"内部 (中位 {e3m['内部·约束·调整后']:.2f})")
ax.set_title(f"{len(E3)} 只主动基金近 5 年周收益: 解释比例的分布 (权重非负合计为 1)", loc="left", fontsize=12.5); ax.legend(frameon=False); ax.grid(alpha=0.25)
ax = axes[1, 1]; pv = c1p["样本外解释比例"].sort_values("我们"); yy_ = np.arange(len(pv))
ax.barh(yy_ - 0.18, pv["我们"], 0.36, color=CO, label="我们的五风格"); ax.barh(yy_ + 0.18, pv["内部"], 0.36, color=CI, label="内部 8 个")
ax.set_yticks(yy_); ax.set_yticklabels(pv.index, fontsize=11); ax.axvline(0, color="#333", lw=0.8)
ax.set_title("确认公开风格指数: 用过去 104 周的关系复现下一周超额, 样本外解释比例", loc="left", fontsize=12.5); ax.legend(frameon=False, loc="lower right"); ax.grid(alpha=0.25, axis="x")
fig.suptitle(f"我们的五风格 对 内部常用风格 (8 个) —— 解释能力  (信号月末 {sig[K0].date()} 至 {sig[TR - 1].date()})", fontsize=16, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "r32_explain.png", dpi=90); plt.close(fig)

fig, axes = plt.subplots(1, 3, figsize=(24, 8.2))
for ax, M, ttl in ((axes[0], OUR_M, "我们的五条风格指数"), (axes[1], INT_M, "内部 8 个风格指数")):
    Cm = M.corr(); im = ax.imshow(Cm.values, cmap="RdBu_r", vmin=-1, vmax=1); ax.set_xticks(range(len(Cm))); ax.set_yticks(range(len(Cm)))
    ax.set_xticklabels(Cm.columns, rotation=45, fontsize=11); ax.set_yticklabels(Cm.columns, fontsize=11)
    for i in range(len(Cm)):
        for j in range(len(Cm)):
            ax.text(j, i, f"{Cm.values[i, j]:.2f}", ha="center", va="center", fontsize=9.5, color="white" if abs(Cm.values[i, j]) > 0.6 else "#222")
    r_ = redund(M); ax.set_title(f"{ttl}: 月超额两两相关\n有效个数 {r_['有效个数']:.1f} / {r_['风格个数']} 个", loc="left", fontsize=12.5)
ax = axes[2]
ks = [("C2 一阶自相关", C2O["月超额一阶自相关(均值)"], C2I["月超额一阶自相关(均值)"]), ("C2 排名对下月秩相关", C2O["过去12个月排名对下月的秩相关"], C2I["过去12个月排名对下月的秩相关"]),
      ("C4 得分秩自相关 隔 1 月", C4O["得分秩自相关·隔1个月"], C4I["得分秩自相关·隔1个月"]), ("C4 得分秩自相关 隔 12 月", C4O["得分秩自相关·隔12个月"], C4I["得分秩自相关·隔12个月"]),
      ("C4 主导风格 12 月不变", C4O["主导风格12个月后不变%(不唯一记为变)"] / 100, C4I["主导风格12个月后不变%(不唯一记为变)"] / 100)]
yk = np.arange(len(ks))[::-1]
ax.barh(yk + 0.18, [k[1] for k in ks], 0.36, color=CO, label="我们"); ax.barh(yk - 0.18, [k[2] for k in ks], 0.36, color=CI, label="内部 · 总分")
for y_, k in zip(yk, ks):
    ax.text(k[1] + 0.01, y_ + 0.18, f"{k[1]:.2f}", va="center", fontsize=10); ax.text(k[2] + 0.01, y_ - 0.18, f"{k[2]:.2f}", va="center", fontsize=10)
ax.set_yticks(yk); ax.set_yticklabels([k[0] for k in ks], fontsize=11); ax.axvline(0, color="#333", lw=0.8); ax.legend(frameon=False, loc="lower right"); ax.grid(alpha=0.25, axis="x")
ax.set_title("状态的持续与个股归属的稳定", loc="left", fontsize=12.5)
fig.suptitle("我们的五风格 对 内部常用风格 —— 对市场风格状态的确认度", fontsize=16, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.93)); fig.savefig(OUT / "r32_confirm.png", dpi=90); plt.close(fig)

nav = lambda M: np.exp(np.log1p(M).cumsum())  # noqa: E731
fig, axes = plt.subplots(1, 2, figsize=(24, 8))
for ax, M, ttl in ((axes[0], OUR_M, "我们的五条风格指数"), (axes[1], INT_M, "内部 8 个风格指数")):
    for c in M.columns:
        ax.plot(M.index, nav(M[c]), lw=1.8, label=c)
    ax.set_yscale("log"); ax.yaxis.set_major_formatter(TXT); ax.yaxis.set_minor_formatter(TXT); ax.grid(alpha=0.25, which="both"); ax.legend(frameon=False, fontsize=10.5, ncol=2, loc="upper left"); ax.set_title(f"{ttl}: 相对中证全指的净值 (对数坐标)", loc="left", fontsize=12.5)
fig.suptitle("两套风格指数的相对走势 (持有期口径, 2010-01 至 2026-07)", fontsize=16, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.93)); fig.savefig(OUT / "r32_style_nav.png", dpi=90); plt.close(fig)
print("DONE")
