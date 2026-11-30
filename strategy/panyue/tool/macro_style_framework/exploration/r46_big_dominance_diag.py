"""第四十六轮 (SPEC.4.88): 主导风格为何总偏大市值 —— 纯诊断。
一 市值暴露 (得分与对数流通市值秩相关; 指数成分的流通市值分位与覆盖比例);
二 量纲 (得分尺度; 指数周收益缩放成单位方差后两种判定是否逐月不变);
三 与基准相似度 (156 周相关; 单风格解释度第一 = 与基准相关最高 的一致率);
四 换目标对照 (全 A 等权为目标; 个股截面回归的风格收益 t)。输出 live/rounds/r46/results/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r46_big_dominance_diag.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "style_index_monitor" / "exploration"))
import nation_lib as N  # noqa: E402
import style_lib as L  # noqa: E402

assert L.LIVE, "须 STYLE_LIVE=1"
OUT = HERE.parent / "live" / "rounds" / "r46" / "results"; OUT.mkdir(parents=True, exist_ok=True)
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]; CN = dict(zip(STY, ["低波红利", "小微", "价值", "成长", "国家", "大市值"]))
WIN = 156

P = L.build_cache(); sig, cols = P["sig"], P["cols"]
S, _ = N.five_style(P)
S["big"] = pd.read_parquet(N.R13 / "style_score_big.parquet").reindex(index=sig, columns=cols)
E = L.Engine(P)
CUR = pd.read_csv(N.R13 / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
PK = {s: E.picks(S[s]) for s in STY}
for s in STY:
    assert float((E.index(PK[s]) - CUR[s].reindex(E.out_days)).abs().max()) < 1e-12   # 现行指数逐位复现
SUMM: dict = {}

# ── 一 市值暴露 ──
lmv = np.log(np.where(E.mv > 0, E.mv, np.nan))
rows = []
for k in range(len(sig)):
    u = E.univ[k] & np.isfinite(lmv[k]); n = u.sum()
    if n < 100:
        continue
    pct = pd.Series(lmv[k][u]).rank(pct=True).to_numpy(); pfull = np.full(len(cols), np.nan); pfull[u] = pct
    tot = np.nansum(E.mv[k][u])
    for s in STY:
        z = S[s].values[k]; m = u & np.isfinite(z)
        rc = pd.Series(z[m]).rank().corr(pd.Series(lmv[k][m]).rank())
        p = PK[s][k]; w = E._w(k, p, "sqrt_mv")
        rows.append({"月末": sig[k], "风格": CN[s], "得分与对数市值秩相关": rc, "成分加权市值分位": float(np.nansum(w * pfull[p])),
                     "成分市值占全A": float(np.nansum(E.mv[k][p]) / tot), "成分只数": len(p)})
EXPO = pd.DataFrame(rows); EXPO.to_csv(OUT / "size_exposure_monthly.csv", index=False, encoding="utf-8-sig")
SUMM["市值暴露_全期均值"] = EXPO.groupby("风格")[["得分与对数市值秩相关", "成分加权市值分位", "成分市值占全A"]].mean().round(3).to_dict("index")

# ── 二 量纲: 得分尺度 ──
sc = {}
for s in STY:
    v = S[s].where(E.univ)
    sc[CN[s]] = {"截面标准差均值": float(v.std(axis=1).mean()), "最大绝对值均值": float(v.abs().max(axis=1).mean()),
                 "偏度均值": float(v.skew(axis=1).mean())}
SUMM["得分尺度"] = sc

# ── 周收益 ──
wk = lambda r: (1 + r).groupby(pd.Grouper(freq="W-FRI")).prod() - 1  # noqa: E731
D = CUR[STY].reindex(E.out_days)
XW = wk(D)
TGT = {"中证全指全收益": wk(CUR["bench"].reindex(E.out_days)), "全A可投等权": wk(E.index_from_mask(E.univ, "equal"))}
SIGS = [s for s in sig if s >= XW.index[0] + pd.Timedelta(weeks=WIN) and s <= XW.index[-1]]


def r2(Xv, yv, c):
    Z = np.column_stack([np.ones(len(yv))] + [Xv[:, k] for k in c]); e = yv - Z @ np.linalg.lstsq(Z, yv, rcond=None)[0]
    return 1 - (e ** 2).sum() / ((yv - yv.mean()) ** 2).sum()


def window(y, X, s):
    yy = y[y.index <= s].tail(WIN); XX = X.reindex(yy.index)
    m = np.all(np.isfinite(XX.to_numpy()), 1) & np.isfinite(yy.to_numpy())
    return yy.to_numpy()[m], XX.to_numpy()[m]


def single_r2_top(yv, Xv):
    return STY[int(np.argmax([r2(Xv, yv, [k]) for k in range(len(STY))]))]


def contrib_top(yv, Xv):
    Z = np.column_stack([np.ones(len(yv)), Xv]); b = np.linalg.lstsq(Z, yv, rcond=None)[0][1:]
    c = b * np.array([np.cov(Xv[:, i], yv)[0, 1] for i in range(len(STY))]) / np.var(yv, ddof=1)
    return STY[int(np.argmax(c))], c


DOM, CORR, CONTR = {}, [], []
for s in SIGS:
    for tn, y in TGT.items():
        yv, Xv = window(y, XW, s)
        DOM.setdefault(f"单风格解释度法·{tn}", {})[s] = single_r2_top(yv, Xv)
        top, c = contrib_top(yv, Xv); DOM.setdefault(f"线性贡献法·{tn}", {})[s] = top
        Xs = Xv / Xv.std(0, ddof=1)                                            # 量纲检验: 各自缩放成单位方差
        DOM.setdefault(f"单风格解释度法·{tn}·单位方差", {})[s] = single_r2_top(yv, Xs)
        DOM.setdefault(f"线性贡献法·{tn}·单位方差", {})[s] = contrib_top(yv, Xs)[0]
        cr = [np.corrcoef(Xv[:, i], yv)[0, 1] for i in range(len(STY))]
        CORR.append({"月末": s, "目标": tn, **{CN[st]: cr[i] for i, st in enumerate(STY)}, "相关最高": STY[int(np.argmax(cr))]})
        if tn == "中证全指全收益":
            CONTR.append({"月末": s, **{CN[st]: c[i] for i, st in enumerate(STY)}})
CORR = pd.DataFrame(CORR); CORR.to_csv(OUT / "corr_with_target_monthly.csv", index=False, encoding="utf-8-sig")
pd.DataFrame(CONTR).to_csv(OUT / "linear_contrib_monthly.csv", index=False, encoding="utf-8-sig")

for tn in TGT:
    cm = CORR[CORR["目标"] == tn].set_index("月末")["相关最高"]
    for meth in ("单风格解释度法", "线性贡献法"):
        a = pd.Series(DOM[f"{meth}·{tn}"]); b = pd.Series(DOM[f"{meth}·{tn}·单位方差"])
        SUMM.setdefault("量纲检验_缩放前后逐月一致率", {})[f"{meth}·{tn}"] = float((a == b).mean())
        SUMM.setdefault("排序第一与相关最高一致率", {})[f"{meth}·{tn}"] = float((a == cm.reindex(a.index)).mean())
SUMM["与目标相关_全期均值"] = CORR.groupby("目标")[[CN[s] for s in STY]].mean().round(3).to_dict("index")

# ── 四② 截面法: 日度个股收益对六个得分回归, 周加总, 156 周均值的 Newey–West t ──
px = E.px; FR = []
for k in range(len(E.e)):
    e, x = E.e[k], E.x[k]
    Z = np.column_stack([S[s].values[k] for s in STY])
    blk = px[e: x + 1]; R = blk[1:] / blk[:-1] - 1
    m = E.univ[k] & np.all(np.isfinite(Z), 1) & np.all(np.isfinite(R), 0)
    if m.sum() < 200:
        FR.append(np.full((len(R), len(STY)), np.nan)); continue
    A = np.column_stack([np.ones(m.sum()), Z[m]])
    FR.append(np.linalg.lstsq(A, R[:, m].T, rcond=None)[0][1:].T)
FR = pd.DataFrame(np.vstack(FR), index=E.out_days, columns=STY)
FRW = FR.groupby(pd.Grouper(freq="W-FRI")).sum(min_count=1)
FRW.to_csv(OUT / "xs_factor_return_weekly.csv", encoding="utf-8-sig")

# 补充 (登记之外的稳健性): 每个风格单独做截面回归 —— 联合回归里大市值与小微都是规模, 互相分走规模效应
FU = []
for k in range(len(E.e)):
    e, x = E.e[k], E.x[k]; blk = px[e: x + 1]; R = blk[1:] / blk[:-1] - 1; row = []
    for s in STY:
        z = S[s].values[k]; m = E.univ[k] & np.isfinite(z) & np.all(np.isfinite(R), 0)
        zc = z[m] - z[m].mean(); row.append((R[:, m] - R[:, m].mean(1, keepdims=True)) @ zc / (zc @ zc) if m.sum() >= 200 else np.full(len(R), np.nan))
    FU.append(np.column_stack(row))
FUW = pd.DataFrame(np.vstack(FU), index=E.out_days, columns=STY).groupby(pd.Grouper(freq="W-FRI")).sum(min_count=1)


def nw_t(v, lag=4):
    v = v[np.isfinite(v)]; n = len(v); mu = v.mean(); e = v - mu
    g = (e @ e) / n + 2 * sum((1 - j / (lag + 1)) * (e[j:] @ e[:-j]) / n for j in range(1, lag + 1))
    return mu / np.sqrt(g / n)


XT = []
for s in SIGS:
    w = FRW[FRW.index <= s].tail(WIN)
    t = [nw_t(w[st].to_numpy()) for st in STY]
    DOM.setdefault("截面法(风格收益t最大)", {})[s] = STY[int(np.nanargmax(t))]
    wu = FUW[FUW.index <= s].tail(WIN); tu = [nw_t(wu[st].to_numpy()) for st in STY]
    DOM.setdefault("截面法·单风格回归(补充)", {})[s] = STY[int(np.nanargmax(tu))]
    XT.append({"月末": s, **{CN[st]: t[i] for i, st in enumerate(STY)}, **{f"{CN[st]}·单独": tu[i] for i, st in enumerate(STY)}})
pd.DataFrame(XT).to_csv(OUT / "xs_factor_t_monthly.csv", index=False, encoding="utf-8-sig")

DM = pd.DataFrame(DOM).replace(CN); DM.index.name = "月末"; DM.to_csv(OUT / "dominant_by_method.csv", encoding="utf-8-sig")
SUMM["主导风格分布(月数)"] = {c: DM[c].value_counts().to_dict() for c in DM.columns}
SUMM["月数"] = len(DM); SUMM["区间"] = [str(DM.index[0].date()), str(DM.index[-1].date())]
(OUT / "r46_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float))
