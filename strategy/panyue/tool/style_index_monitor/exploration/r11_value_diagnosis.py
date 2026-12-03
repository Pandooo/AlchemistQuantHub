"""r11 之一 (SPEC.4.23): 价值风格截面解释力偏弱的诊断。描述性, 不改设计。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import pool as PL  # noqa: E402

SRC, OUT = L.PROJ / "rounds" / "r7" / "results", L.PROJ / "rounds" / "r11" / "results"
OUT.mkdir(parents=True, exist_ok=True)
K0, STY, CN = 36, L.STYLES, L.CN
POOL = PL.POOL_ADOPTED
SW = {801010: "农林牧渔", 801020: "采掘(旧)", 801030: "基础化工", 801040: "钢铁", 801050: "有色金属", 801060: "建筑建材(旧)", 801070: "机械设备(旧)", 801080: "电子",
      801090: "交运设备(旧)", 801100: "信息设备(旧)", 801110: "家用电器", 801120: "食品饮料", 801130: "纺织服饰", 801140: "轻工制造", 801150: "医药生物", 801160: "公用事业",
      801170: "交通运输", 801180: "房地产", 801190: "金融服务(旧)", 801200: "商贸零售", 801210: "社会服务", 801220: "信息服务(旧)", 801230: "综合", 801710: "建筑材料",
      801720: "建筑装饰", 801730: "电力设备", 801740: "国防军工", 801750: "计算机", 801760: "传媒", 801770: "通信", 801780: "银行", 801790: "非银金融", 801880: "汽车",
      801890: "机械设备", 801950: "煤炭", 801960: "石油石化", 801970: "环保", 801980: "美容护理"}
CONSUMER = {801120, 801110, 801150, 801980, 801210, 801200, 801130, 801140, 801880, 801010}   # 申万五大板块划分里的「消费」
P = L.build_cache()
sig, cols, T = P["sig"], P["cols"], len(P["sig"])
U, MV, RET = P["univ"].values, P["mv"].values.astype(float), P["ret"].values.astype(float)
WT = np.sqrt(MV)
S = {s: pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=sig, columns=cols).values.astype(float) for s in STY}
zc: dict = {}
L.style_scores(P, {s: [[k] for k in ks] for s, ks in POOL.items()}, zc)
Z = {k: zc[k].values.astype(float) for ks in POOL.values() for k in ks}
WM = pd.read_csv(SRC / "feature_weights_monthly.csv", index_col=0, parse_dates=True)
SEG = {"2013–2016": ("2012-12", "2016-11"), "2017–2021": ("2016-12", "2021-11"), "2022–2026": ("2021-12", "2026-12"), "全样本": ("2012-12", "2026-12")}


def wls(y, X, w):
    sw_ = np.sqrt(w)
    b, *_ = np.linalg.lstsq(X * sw_[:, None], y * sw_, rcond=None)
    res = y - X @ b
    return b, 1 - np.sum(w * res ** 2) / np.sum(w * (y - np.average(y, weights=w)) ** 2)


def seg_mean(x: pd.Series):
    return {nm: float(x.loc[a:b].mean()) for nm, (a, b) in SEG.items()}


# ── 1 弱在哪些年份: 单独解释比例 / 独有贡献 / 因子收益 ──
rows, fr = [], []
for t in range(K0, T):
    ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(WT[t]) & np.all([~np.isnan(S[s][t]) for s in STY], axis=0)
    y, w, one = RET[t][ok], WT[t][ok], np.ones((int(ok.sum()), 1))
    X = np.column_stack([S[s][t][ok] for s in STY])
    b, r_all = wls(y, np.hstack([one, X]), w)
    r = {"date": sig[t], "四风格": r_all}
    for i, s in enumerate(STY):
        r[f"单独|{CN[s]}"] = wls(y, np.hstack([one, X[:, [i]]]), w)[1]
        r[f"独有|{CN[s]}"] = r_all - wls(y, np.hstack([one, np.delete(X, i, axis=1)]), w)[1]
    rows.append(r); fr.append(b[1:])
D1 = pd.DataFrame(rows).set_index("date")
FR = pd.DataFrame(np.array(fr), index=D1.index, columns=[CN[s] for s in STY])
t1 = []
for s in STY:
    c = CN[s]
    for nm, (a, b_) in SEG.items():
        f_ = FR[c].loc[a:b_]
        t1.append({"风格": c, "时段": nm, "单独解释比例%": D1[f"单独|{c}"].loc[a:b_].mean() * 100, "独有贡献%": D1[f"独有|{c}"].loc[a:b_].mean() * 100,
                   "因子收益月均%": f_.mean() * 100, "因子收益月波动%": f_.std() * 100, "因子收益t": f_.mean() / f_.std() * np.sqrt(len(f_)),
                   "因子收益绝对值月均%": f_.abs().mean() * 100})
T1 = pd.DataFrame(t1)
T1.round(3).to_csv(OUT / "d1_by_period.csv", index=False, encoding="utf-8")
YR = D1[[c for c in D1.columns if c.startswith("单独|")]].groupby(D1.index.year).mean() * 100
YR.round(2).to_csv(OUT / "d1_single_r2_by_year.csv", encoding="utf-8")

# ── 2 弱在原料还是弱在合成 ──
t2 = []
for s in STY:
    ks = POOL[s]
    un, cp = [], []
    for t in range(K0, T):
        Zt = np.column_stack([np.nan_to_num(Z[k][t]) for k in ks])        # 特征缺失按 0 (与合成时一致)
        ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(WT[t]) & ~np.isnan(S[s][t])
        y, w, one = RET[t][ok], WT[t][ok], np.ones((int(ok.sum()), 1))
        r_un = wls(y, np.hstack([one, Zt[ok]]), w)[1]
        n, p = int(ok.sum()), len(ks)
        un.append(1 - (1 - r_un) * (n - 1) / (n - p - 1)); cp.append(wls(y, np.hstack([one, S[s][t][ok][:, None]]), w)[1])
    t2.append({"风格": CN[s], "特征个数": len(ks), "原料上限(不加约束, 调整后)%": np.mean(un) * 100, "合成成一个得分%": np.mean(cp) * 100, "合成保留的比例": np.mean(cp) / np.mean(un)})
T2 = pd.DataFrame(t2)
T2.round(3).to_csv(OUT / "d2_raw_vs_composite.csv", index=False, encoding="utf-8")

# ── 3 哪些特征在贡献 (价值的 14 个) ──
t3 = []
for k in POOL["valq"]:
    r2, cr, coef = [], {s: [] for s in STY}, []
    for t in range(K0, T):
        z = Z[k][t]
        ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(WT[t]) & ~np.isnan(z)
        y, w, one = RET[t][ok], WT[t][ok], np.ones((int(ok.sum()), 1))
        b, r = wls(y, np.hstack([one, z[ok][:, None]]), w)
        r2.append(r); coef.append(b[1])
        for s in STY:
            o2 = ok & ~np.isnan(S[s][t])
            cr[s].append(np.corrcoef(z[o2], S[s][t][o2])[0, 1])
    coef = np.array(coef)
    col = f"价值:{L.DESC_CN.get(k, k)}"
    t3.append({"编号": k, "特征": L.DESC_CN.get(k, k), "方向": "+" if L.DESC_SIGN[k] > 0 else "−", "单独解释比例%": np.mean(r2) * 100,
               "样本外平均权重": float(WM[col].iloc[K0:].mean()) if col in WM else np.nan, "最近12月权重": float(WM[col].iloc[-12:].mean()) if col in WM else np.nan,
               "按经济方向的因子收益月均%": coef.mean() * 100, "因子收益t": coef.mean() / coef.std() * np.sqrt(len(coef)), "因子收益月波动%": coef.std() * 100,
               **{f"与{CN[s]}得分相关": float(np.mean(cr[s])) for s in STY}})
T3 = pd.DataFrame(t3).sort_values("单独解释比例%", ascending=False)
T3.round(3).to_csv(OUT / "d3_value_features.csv", index=False, encoding="utf-8")

# ── 4 选出来的是不是消费 / 5 与行业走势的关系 ──
E = L.Engine(P)
ind = P["ind"].values
picks = {s: E.picks(pd.DataFrame(S[s], index=sig, columns=cols)) for s in STY}
comp = {s: [] for s in STY}
for s in STY:
    for t in range(K0, T):
        p = picks[s][t]; w = np.sqrt(MV[t, p]); w = w / w.sum()
        comp[s].append(pd.Series(w).groupby(ind[t, p]).sum())
    comp[s] = pd.DataFrame(comp[s], index=sig[K0:]).fillna(0.0)
uni = []
for t in range(K0, T):
    p = np.flatnonzero(U[t]); w = np.sqrt(MV[t, p]); w = w / w.sum()
    uni.append(pd.Series(w).groupby(ind[t, p]).sum())
UNI = pd.DataFrame(uni, index=sig[K0:]).fillna(0.0)
cons_cols = lambda df: [c for c in df.columns if int(c) in CONSUMER]  # noqa: E731
t4 = []
for nm, (a, b_) in SEG.items():
    row = {"时段": nm, "全市场的消费类占比%": UNI.loc[a:b_, cons_cols(UNI)].sum(1).mean() * 100}
    for s in STY:
        row[f"{CN[s]}的消费类占比%"] = comp[s].loc[a:b_, cons_cols(comp[s])].sum(1).mean() * 100
    top = comp["valq"].loc[a:b_].mean().sort_values(ascending=False).head(8)
    row["价值的前八大行业"] = "、".join(f"{SW.get(int(c), c)} {v * 100:.0f}%" for c, v in top.items())
    t4.append(row)
T4 = pd.DataFrame(t4)
T4.round(1).to_csv(OUT / "d4_industry_composition.csv", index=False, encoding="utf-8")
vc = comp["valq"]
detail = pd.DataFrame({"价值占比%": vc.mean() * 100, "全市场占比%": UNI.mean().reindex(vc.columns) * 100})
detail["超配(百分点)"] = detail["价值占比%"] - detail["全市场占比%"]
detail.index = [SW.get(int(c), c) for c in detail.index]
detail.sort_values("超配(百分点)", ascending=False).round(1).to_csv(OUT / "d4_value_industry_overweight.csv", encoding="utf-8")

idx = pd.DataFrame({s: E.index(picks[s]) for s in STY})
ex_m = E._period(idx, "ME").sub(E.bench_m, axis=0).loc["2013-01":]
ind_ex = E.idx_m.sub(E.bench_m, axis=0)
corr = {}
for c in P["sw_codes"]:
    col = f"{c}.INDX"
    if col in ind_ex.columns and ind_ex[col].loc["2013-01":].notna().sum() >= 60:
        corr[SW.get(int(c), c)] = {CN[s]: float(ex_m[s].corr(ind_ex[col])) for s in STY}
T5 = pd.DataFrame(corr).T
T5["属于消费类"] = [any(SW.get(c) == n for c in CONSUMER) for n in T5.index]
T5.sort_values("价值", ascending=False).round(2).to_csv(OUT / "d5_style_industry_corr.csv", encoding="utf-8")
anchor = {nm: float(ex_m["valq"].loc[a:b_].corr((E.idx_m["000932.XSHG"] - E.bench_m).loc[a:b_])) for nm, (a, b_) in SEG.items()} if "000932.XSHG" in E.idx_m.columns else {}

pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 200)
print("[1 分时段]\n", T1.round(2).to_string(index=False))
print("\n[1 分年 单独解释比例%]\n", YR.round(2).to_string())
print("\n[2 原料 vs 合成]\n", T2.round(2).to_string(index=False))
print("\n[3 价值的 14 个特征]\n", T3.round(2).to_string(index=False))
print("\n[4 行业构成]\n", T4.round(1).to_string(index=False))
print("\n[4 价值相对全市场的行业超低配 (前 8 / 后 6)]\n", detail.sort_values("超配(百分点)", ascending=False).round(1).iloc[list(range(8)) + list(range(-6, 0))].to_string())
print("\n[5 风格月超额与行业月超额的相关 (按价值排序, 前 8 / 后 6)]\n", T5.sort_values("价值", ascending=False).round(2).iloc[list(range(8)) + list(range(-6, 0))].to_string())
print("\n中证消费锚分段:", {k: round(v, 2) for k, v in anchor.items()})
(OUT / "d_summary.json").write_text(json.dumps({"by_period": T1.to_dict("records"), "raw_vs_composite": T2.to_dict("records"), "features": T3.to_dict("records"),
                                                "industry": T4.to_dict("records"), "anchor_by_period": anchor}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print("DONE")
