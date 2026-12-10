"""r17b (SPEC.4.32 之三): 选因子方案的比较 —— 只看合成分本身在各风格范围内的预测力, 不涉及组合构造。
方案 A0–A8 的定义见 SPEC.4.32; 全部只用已走完的持有期 (月末 t 用第 t−2 期及以前)。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r17b_factor_schemes.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r17_lib as RL  # noqa: E402
from r17_lib import CN, EL, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r17" / "results"
C = PL.Ctx(); FA = EL.Factors()
TS, TR = RL.cut_index(C.sig)
T0, sig, n = RL.T0, C.sig, C.n
fm = np.load(OUT / "factor_monthly.npz"); IC, TOP, BOT = fm["IC"], fm["TOP"], fm["BOT"]
LAB = np.load(OUT / "rolling_labels.npz")


def mask_from_picks(picks):
    m = np.zeros((C.T, n), dtype=bool)
    for t, p in enumerate(picks):
        m[t, p] = True
    return m


SCOPE = {s: mask_from_picks(C.E.picks(C.S5[s], pct=0.30)) for s in STY}          # 风格范围: 得分最高的 30%
INDEX = {s: mask_from_picks(C.E.picks(C.S5[s])) for s in STY}                    # 风格指数成分: 得分最高的 10%
ICS = {}
for s in STY:
    ICS[s] = FA.domain_ic(SCOPE[s], C.RET); print("范围内秩相关:", CN[s], flush=True)
np.savez_compressed(OUT / "scope_ic.npz", **ICS)
ind = np.nan_to_num(C.P["ind"].values, nan=-1).astype(int)
SZ = np.stack([np.nan_to_num(C.S5[s].values.astype(float)) for s in STY], axis=2)
MV = C.MV


import r17_sel as SEL  # noqa: E402

SEL.init(IC, TOP, BOT, LAB, ICS, STY, FA.model, FA.R, C.U)
SCHEMES = SEL.SCHEMES


def spearman(a, b):
    ok = ~np.isnan(a) & ~np.isnan(b)
    if ok.sum() < 30:
        return np.nan
    return float(np.corrcoef(pd.Series(a[ok]).rank().values, pd.Series(b[ok]).rank().values)[0, 1])


rows, SELLOG = [], {}
for t in range(T0, TS):
    gsel = {k: fn(t) for k, fn in SEL.GLOBAL.items()}
    for k_s, s in enumerate(STY):
        sel = dict(gsel) | {k: SEL.select(k, t, k_s) for k in SCHEMES if k not in gsel}
        idx = np.flatnonzero(SCOPE[s][t])
        X = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), SZ[t, idx]] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])
        Xp = np.linalg.pinv(X)
        y = C.RET[t, idx] if t < TR else np.full(len(idx), np.nan)
        inidx = INDEX[s][t, idx]
        for name in SCHEMES:
            f, w = sel[name]
            rec = {"date": sig[t], "风格": CN[s], "方案": name, "入选个数": int(len(f))}
            if len(f) == 0:
                rows.append(rec); continue
            R = FA.R[f, t][:, idx].astype(np.float32); okf = ~np.isnan(R)
            rec["当月无值的个数"] = int((~okf.any(axis=1)).sum())
            if k_s == 0 and len(f) > 2:                                          # 入选因子在全市场截面上两两排序相关 (绝对值) 的均值
                Xa = FA.R[f, t][:, C.U[t]].astype(np.float32); Xa = np.where(np.isnan(Xa), 0.5, Xa) - 0.5
                with np.errstate(invalid="ignore", divide="ignore"):
                    cc = np.abs(np.nan_to_num(np.corrcoef(Xa)))
                rec["入选因子两两相关均值"] = float(cc[np.triu_indices(len(f), 1)].mean())
            raw = (np.where(okf, R - 0.5, 0.0) * w[:, None]).sum(axis=0) / np.abs(w).sum()
            neu = raw - X @ (Xp @ raw)
            if t < TR:
                rec["秩相关_原始"] = spearman(raw, y); rec["秩相关_去风格"] = spearman(neu, y); rec["秩相关_指数成分内"] = spearman(np.where(inidx, neu, np.nan), y)
                oky = ~np.isnan(y); k3 = max(1, int(oky.sum() / 3)); o = np.argsort(np.where(oky, neu, -np.inf), kind="stable")[-k3:]
                rec["头部三分之一超额"] = float(y[o].mean() - y[oky].mean())
            rows.append(rec)
            if name in ("A0 基线",) and k_s == 0:
                SELLOG[str(sig[t].date())] = [FA.codes[j] for j in f]
    if (t - T0) % 24 == 0:
        print("  ", sig[t].date(), flush=True)
D = pd.DataFrame(rows)
D.to_parquet(OUT / "scheme_monthly.parquet")
(OUT / "A0_selected_by_month.json").write_text(json.dumps(SELLOG, ensure_ascii=False), encoding="utf-8")


def seg_stats(g: pd.DataFrame) -> dict:
    o = {}
    for col, tag in (("秩相关_去风格", "去风格"), ("秩相关_原始", "原始"), ("秩相关_指数成分内", "成分内")):
        st = RL.ic_stats(g[col])
        o |= {f"{tag}: 均值": st["秩相关均值"], f"{tag}: 信息比率": st["信息比率"], f"{tag}: 月胜率%": st["月胜率%"]}
    x = g["头部三分之一超额"].dropna(); v = np.exp(np.log1p(x).cumsum())
    o["头部超额年化%"] = float(x.mean() * 1200); o["头部超额最大回撤%"] = float((v / np.maximum.accumulate(np.maximum(v, 1.0)) - 1).min() * 100) if len(v) else np.nan
    o["入选个数"] = float(g["入选个数"].mean()); o["当月无值的个数"] = float(g["当月无值的个数"].mean())
    return o


real = D[D["date"] < sig[TR]] if TR < len(sig) else D
real = D[D["date"].isin(sig[T0:TR])]
tabs = []
for seg, m in (("全样本", real["date"] >= sig[0]), ("前段", real["date"] < RL.H2), ("后段", real["date"] >= RL.H2)):
    for (st, sc), g in real[m].groupby(["风格", "方案"]):
        tabs.append({"分段": seg, "风格": st, "方案": sc, **seg_stats(g)})
TAB = pd.DataFrame(tabs)
TAB.round(4).to_csv(OUT / "scheme_compare.csv", index=False, encoding="utf-8")
KEY = "去风格: 信息比率"
P = TAB.pivot_table(index="方案", columns=["分段", "风格"], values=KEY)
avg = TAB.groupby(["方案", "分段"])[[KEY, "去风格: 月胜率%", "去风格: 均值", "头部超额年化%", "头部超额最大回撤%", "入选个数"]].mean().unstack("分段")
base = "A0 基线"
verdict = {}
for sc in SCHEMES:
    if sc == base:
        continue
    both = bool(avg.loc[sc, (KEY, "前段")] >= avg.loc[base, (KEY, "前段")] and avg.loc[sc, (KEY, "后段")] >= avg.loc[base, (KEY, "后段")])
    n_sty = int(sum(P.loc[sc, ("全样本", CN[s])] >= P.loc[base, ("全样本", CN[s])] for s in STY))
    verdict[sc] = {"五风格平均_全样本": float(avg.loc[sc, (KEY, "全样本")]), "前后两段都不低于基线": both, "不低于基线的风格数": n_sty, "可替换基线": bool(both and n_sty >= 4)}
verdict[base] = {"五风格平均_全样本": float(avg.loc[base, (KEY, "全样本")])}
ok_list = [k for k, v in verdict.items() if v.get("可替换基线")]
pick = max(ok_list, key=lambda k: verdict[k]["五风格平均_全样本"]) if ok_list else base
summ = {"sample": [str(sig[T0].date()), str(sig[TR - 1].date())], "n_months": TR - T0, "verdict": verdict, "pick": pick,
        "win_rate_full": {sc: {CN[s]: float(TAB[(TAB["分段"] == "全样本") & (TAB["方案"] == sc) & (TAB["风格"] == CN[s])]["去风格: 月胜率%"].iloc[0]) for s in STY} for sc in SCHEMES}}
(OUT / "r17b_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")

pd.set_option("display.width", 320); pd.set_option("display.max_columns", 60)
full = TAB[TAB["分段"] == "全样本"]
for col in (KEY, "去风格: 月胜率%", "去风格: 均值", "原始: 信息比率", "原始: 月胜率%", "成分内: 月胜率%", "头部超额年化%", "头部超额最大回撤%", "入选个数", "当月无值的个数"):
    pt = full.pivot(index="方案", columns="风格", values=col)[[CN[s] for s in STY]]; pt["平均"] = pt.mean(axis=1)
    print("\n==", col); print(pt.round(3).to_string())
print("\n== 五风格平均的去风格信息比率: 全样本 / 前段 / 后段"); print(avg[KEY].round(3).to_string())
print(json.dumps(verdict, ensure_ascii=False, indent=1)); print("取:", pick)
print("DONE")
