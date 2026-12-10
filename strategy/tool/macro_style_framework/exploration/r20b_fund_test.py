"""r20b (SPEC.4.39 的「回到基金」): 把候选的产业风格指数作为第六个风格加进基金的收益法风格分解, 看三组达标基金的
回归解释比例、分到它上面的权重、只持有指数的复现年化各提高多少。对照 (事后加的, 非事前登记): 换成「科技行业」(电子、计算机、
通信、传媒的流通市值加权) 作为第六个资产 —— 检验缺的那一块是不是行业本身。各资产一律用不扣费的指数日收益, 口径一致。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r20b_fund_test.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import nnls

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r17_lib as RL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

OUT = PL.ROUNDS / "r20" / "results"
C = PL.Ctx(); a = MatrixAdapter()
TS, TR = RL.cut_index(C.sig)
T0, sig, ent, ext = RL.T0, C.sig, C.P["entry"], C.P["exit"]
ind = np.nan_to_num(C.P["ind"].values, nan=-1).astype(int)
WIN, MINW, BIG = 52, 40, 1e3
W0 = {"近 10 年年化 ≥ 8%": pd.Timestamp("2016-07-29"), "近 5 年年化 ≥ 10%": pd.Timestamp("2021-07-30"), "近 3 年年化 ≥ 20%": pd.Timestamp("2023-07-31")}
sd = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True).loc[:ext[TR - 1]]
ix = pd.read_csv(OUT / "industrial_index_ret_daily.csv", index_col=0, parse_dates=True)
D = sd[STY + ["bench"]].copy(); D.columns = [CN[s] for s in STY] + ["中证全指"]; D["现金"] = 0.0
D["产业"] = ix["主: 锚 + 入选特征"].reindex(D.index)
D["科技行业"] = C.E.index_from_mask(np.isin(ind, [801080, 801750, 801770, 801760]) & C.U, "mv").reindex(D.index)
BASE = [CN[s] for s in STY] + ["中证全指", "现金"]
SETS = {"五风格": BASE, "加产业风格": BASE + ["产业"], "加科技行业 (对照)": BASE + ["科技行业"]}
wk = (1 + D).groupby(pd.Grouper(freq="W-FRI")).prod() - 1
PER = pd.DataFrame({sig[k]: (1 + D.loc[(D.index > ent[k]) & (D.index <= ext[k])]).prod() - 1 for k in range(T0, TR)}).T

FR = pd.read_csv(PL.ROUNDS / "r19" / "results" / "fund_replication.csv", dtype={"基金": str})
N = a.load_frame("gild_cn_fund_nav_equity_mixed_ootv_long", columns=["fundcode", "nvdailygrowthrate"])
N = N[N["fundcode"].isin(set(FR["基金"]))].reset_index()
N = N[(N["biz_date"] >= "2015-06-01") & (N["biz_date"] <= ext[TR - 1])]
G = N.pivot_table(index="biz_date", columns="fundcode", values="nvdailygrowthrate", aggfunc="last").astype(np.float32); del N
GWK = ((1 + G.fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1).where(G.notna().groupby(pd.Grouper(freq="W-FRI")).sum() > 0)
wkx = wk.loc[wk.index.intersection(GWK.index)]; GWK = GWK.reindex(wkx.index)
FP = pd.DataFrame({sig[k]: (1 + G.loc[(G.index > ent[k]) & (G.index <= ext[k])].fillna(0)).prod() - 1 for k in range(T0, TR)}).T
POS = {k: int(np.searchsorted(wkx.index, sig[k], side="right")) for k in range(T0, TR)}
ann = lambda r: float((1 + r).prod() ** (12 / len(r)) - 1) * 100  # noqa: E731


def fit(y, X):
    ok = ~np.isnan(y)
    if ok.sum() < MINW:
        return None, np.nan
    w, _ = nnls(np.vstack([X[ok], BIG * np.ones(X.shape[1])]), np.concatenate([y[ok], [BIG]]))
    w = w / w.sum() if w.sum() > 0 else w
    r = y[ok] - X[ok] @ w
    return w, (1 - r.var() / y[ok].var()) if y[ok].var() > 0 else np.nan


rows = []
for _, fr in FR.iterrows():
    f, gn = fr["基金"], fr["组"]
    ks = [k for k in range(T0, TR) if sig[k] >= W0[gn]]
    yv = GWK[f].values; rec = {"组": gn, "基金": f, "风格分类": fr["风格分类"]}
    for sn, assets in SETS.items():
        X = wkx[assets].values; wt, r2 = [], []
        for k in ks:
            w, q = fit(yv[max(0, POS[k] - WIN):POS[k]], X[max(0, POS[k] - WIN):POS[k]])
            wt.append(w if w is not None else np.full(len(assets), np.nan)); r2.append(q)
        Wf = pd.DataFrame(wt, index=sig[ks], columns=assets); idx = Wf.index[Wf.notna().all(axis=1)]
        if len(idx) < 24:
            break
        rep = (Wf.loc[idx] * PER.loc[idx, assets]).sum(axis=1); rf = FP.loc[idx, f]
        rec |= {f"{sn}: 回归解释比例": float(np.nanmean(r2)), f"{sn}: 复现年化%": ann(rep), f"{sn}: 月度相关": float(rf.corr(rep)), "基金年化%": ann(rf)}
        if len(assets) > len(BASE):
            rec[f"{sn}: 新资产权重%"] = float(Wf.loc[idx, assets[-1]].mean() * 100)
    else:
        rows.append(rec)
RT = pd.DataFrame(rows); RT.round(4).to_csv(OUT / "fund_test.csv", index=False, encoding="utf-8")
S = []
for gn, g in RT.groupby("组", sort=False):
    r = {"组": gn, "只数": int(len(g)), "基金年化中位%": float(g["基金年化%"].median())}
    for sn in SETS:
        r |= {f"{sn}: 解释比例": float(g[f"{sn}: 回归解释比例"].median()), f"{sn}: 复现年化%": float(g[f"{sn}: 复现年化%"].median()), f"{sn}: 月度相关": float(g[f"{sn}: 月度相关"].median())}
        if f"{sn}: 新资产权重%" in g:
            r[f"{sn}: 新资产权重%"] = float(g[f"{sn}: 新资产权重%"].mean())
    S.append(r)
ST = pd.DataFrame(S); ST.round(3).to_csv(OUT / "fund_test_summary.csv", index=False, encoding="utf-8")
(OUT / "r20b_summary.json").write_text(json.dumps(json.loads(ST.round(4).to_json(orient="records", force_ascii=False)), ensure_ascii=False, indent=1), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
print(ST.round(3).T.to_string())
print("各资产 2016-08 以来的年化 %:", {c: round(ann(PER.loc[PER.index >= "2016-07-29", c]), 2) for c in PER.columns if c != "现金"})
print("DONE")
