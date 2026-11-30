"""第十七轮之一 (SPEC.4.50): 用原始数据自建小微的两个特征, 外部得分只作拟合目标。
非流动性 候选: 过去 N 日 |日收益| ÷ 成交额 的平均, N ∈ {5, 20, 60, 120, 250}。
散户交易占比 候选 (聚源资金流向; 小单 < 5 万元, 中单 5–30 万): 小单占比 / 小单换手 / 小中单占比 / 小中单换手, N ∈ {20, 60, 120}。
拟合度 = 每个信号月末可投股票里候选与外部得分的截面秩相关, 重叠月末上取平均。取舍: 最高者, 相差 < 0.005 取窗口更短的。
产物 rounds/r17/results/ (冻结) 或 live/rounds/r17/results/ (延伸): 拟合表、选中特征的月末值 (selfbuilt_features.pkl)。
用法 (项目根目录): [STYLE_LIVE=1] PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r17_selfbuilt_micro_fit.py"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

OUT = L.PROJ / "rounds" / "r17" / "results"; OUT.mkdir(parents=True, exist_ok=True)
P = L.build_cache(); sig, cols, U = P["sig"], P["cols"], P["univ"].values
a = MatrixAdapter()
px = L._mat(a, "ricequant_cn_eq_stock_quote_1d_close_adj").reindex(columns=cols)
amt = L._mat(a, "ricequant_cn_eq_stock_quote_1d_total_turnover").reindex(columns=cols)
mvd = L._mat(a, "gild_cn_eq_stock_valuation_1d_negotiablemv").reindex(columns=cols)
days = px.index
ret = px.pct_change(fill_method=None)
il = (ret.abs() / amt.where(amt > 0)).replace([np.inf, -np.inf], np.nan) * 1e8      # 每亿元成交额对应的价格变动 (排序不受量纲影响)

CF = {}
for side in ("buy", "sell"):
    for sz in ("s", "m", "l", "xl"):
        m = a.get_matrix(f"gild_cn_eq_stock_capflow_1d_{side}_value_{sz}")
        if m.index.nlevels > 1:
            m = m.droplevel([n for n in m.index.names if n != "biz_date"])
        CF[(side, sz)] = m[~m.index.duplicated(keep="last")].sort_index().reindex(index=days, columns=cols)
cf_last = max(v.dropna(how="all").index.max() for v in CF.values())
sm = {sz: CF[("buy", sz)].add(CF[("sell", sz)], fill_value=np.nan) for sz in ("s", "m", "l", "xl")}
tot = sm["s"] + sm["m"] + sm["l"] + sm["xl"]
print(f"资金流向: 至 {cf_last.date()}; 覆盖 (最近一日有值只数) {int(tot.loc[cf_last].notna().sum())}", flush=True)


def at(df: pd.DataFrame, limit=5) -> np.ndarray:
    return L._at(df, sig, cols, limit).values.astype("float64")


CAND = {"非流动性": {}, "散户交易占比": {}}
for N in (5, 20, 60, 120, 250):
    CAND["非流动性"][f"|日收益|÷成交额 {N} 日均值"] = at(il.rolling(N, min_periods=max(N // 2, 3)).mean())
ok_tot = tot.where(tot > 0)
for N in (20, 60, 120):
    mp = N // 2
    s_sum, sm_sum, t_sum = sm["s"].rolling(N, min_periods=mp).sum(), (sm["s"] + sm["m"]).rolling(N, min_periods=mp).sum(), ok_tot.rolling(N, min_periods=mp).sum()
    mv_mean = mvd.where(mvd > 0).rolling(N, min_periods=mp).mean()
    CAND["散户交易占比"][f"小单占比 {N} 日"] = at(s_sum / t_sum)
    CAND["散户交易占比"][f"小单换手 {N} 日"] = at(s_sum / 2 / mv_mean)
    CAND["散户交易占比"][f"小中单占比 {N} 日"] = at(sm_sum / t_sum)
    CAND["散户交易占比"][f"小中单换手 {N} 日"] = at(sm_sum / 2 / mv_mean)
TGT = {"非流动性": at(L._score("remote_gf_amihud_illiq"), 5), "散户交易占比": at(L._score("remote_zxjt_turn_retail"), 25)}


def fit(x: np.ndarray, y: np.ndarray) -> pd.Series:
    out = {}
    for k in range(len(sig)):
        m = U[k] & ~np.isnan(x[k]) & ~np.isnan(y[k])
        if m.sum() >= 300:
            out[sig[k]] = pd.Series(x[k][m]).rank().corr(pd.Series(y[k][m]).rank())
    return pd.Series(out, dtype=float)


rows, PICK = [], {}
for feat, cands in CAND.items():
    res = {nm: fit(v, TGT[feat]) for nm, v in cands.items()}
    tab = pd.DataFrame([{"特征": feat, "候选": nm, "重叠月数": len(s), "拟合度(平均秩相关)": s.mean(), "分年平均的最低值": s.groupby(s.index.year).mean().min(),
                         "最低年份": int(s.groupby(s.index.year).mean().idxmin()), "2015年前": s.loc[:"2014"].mean(), "2015–2020": s.loc["2015":"2020"].mean(), "2021年起": s.loc["2021":].mean(),
                         "覆盖率(最近月末)": float(np.nanmean(~np.isnan(cands[nm][-1][U[-1]])))} for nm, s in res.items()])
    best = tab["拟合度(平均秩相关)"].max()
    near = tab[tab["拟合度(平均秩相关)"] >= best - 0.005].copy()
    near["N"] = near["候选"].str.extract(r"(\d+) 日").astype(int)
    pick = near.sort_values(["N", "拟合度(平均秩相关)"], ascending=[True, False]).iloc[0]["候选"]
    tab["选中"] = tab["候选"] == pick; PICK[feat] = pick
    rows.append(tab)
TAB = pd.concat(rows, ignore_index=True)
TAB.round(4).to_csv(OUT / "selfbuilt_fit.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 20)
print(TAB.round(3).to_string(index=False), flush=True)
FEAT = {"M6": CAND["非流动性"][PICK["非流动性"]], "M8": CAND["散户交易占比"][PICK["散户交易占比"]]}
(OUT / "selfbuilt_features.pkl").write_bytes(pickle.dumps({"pick": PICK, "sig": sig, "cols": cols, "values": FEAT, "capflow_last": str(cf_last.date())}, protocol=4))
(OUT / "r17_fit_summary.json").write_text(json.dumps({"选中": PICK, "资金流向至": str(cf_last.date()), "拟合表": TAB.round(4).to_dict("records")}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("选中:", PICK, "DONE")
