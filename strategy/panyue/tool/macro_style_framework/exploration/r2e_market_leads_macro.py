"""r2e 宏观与风格的对应关系 —— 按「市场领先或同步于宏观」重做 (用户 2026-11-23 意见, 规约 0.3.0 登记)。

r2b 检验的是「已公布的宏观 → 下月风格」, 即宏观领先市场, 结果基本不成立。用户指出市场更有效,
应当领先或同步于宏观数据。本脚本按报告期对齐 (不用发布日), 季度非重叠:
  风格在 q 季的超额  对  宏观量在 q+k 季的变化,  k = −1 (宏观领先) / 0 (同期) / +1 / +2 (市场领先)。
12 个宏观量 × 4 风格 = 每个 k 48 个检验, 运气基线 |t|≥2 约 2.2 个。
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

warnings.filterwarnings("ignore")
OUT = Path(__file__).resolve().parents[1] / "rounds" / "r2" / "results"
A = MatrixAdapter()
STYLES = ["lvd", "micro", "valq", "growth"]
CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长"}
KS = [-1, 0, 1, 2]


def load(name):
    df = A.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df[df.index.notna()].sort_index()
    return df[~df.index.duplicated(keep="last")]


def monthly(s):
    return s.dropna().asfreq("ME")


def fill_jan(s):
    s = monthly(s).copy()
    for y in sorted(set(s.index.year)):
        j, f = pd.Timestamp(y, 1, 31), pd.Timestamp(y, 2, 1) + pd.offsets.MonthEnd(0)
        if j in s.index and f in s.index:
            if pd.isna(s[j]) and pd.notna(s[f]):
                s[j] = s[f]
            elif pd.notna(s[j]) and pd.notna(s[f]):
                s[j] = s[f] = (s[j] + s[f]) / 2
    return s


E = "mkt_cn_macro_edb_"
cred, act, prof, odc, bank = (load(E + n) for n in ("credit_1m_indicator", "activity_1m_indicator", "profit_1m_indicator", "odc_bs_1m_indicator", "bank_assets_1m_indicator"))
ppi = load(E + "ppi_yoy")["CN"]
yld = load("ricequant_cn_macro_yield_1d_tenor")["10Y"].dropna() * 100
M = pd.DataFrame({
    "银行体系总资产同比": monthly(odc["total_assets"]).pct_change(12) * 100,
    "大型银行总资产同比": monthly(bank["large_banks_yoy"]),
    "社融存量同比": monthly(cred["tsf_stock_yoy"]),
    "贷款余额同比": monthly(cred["loan_balance_yoy"]),
    "M1同比": monthly(cred["m1_yoy"]),
    "M1减M2剪刀差": monthly(cred["m1_yoy"]) - monthly(cred["m2_yoy"]),
    "出口同比(3月均)": fill_jan(act["exports_yoy"]).rolling(3).mean(),
    "社零同比(3月均)": fill_jan(act["retail_sales_yoy"]).rolling(3).mean(),
    "工业利润累计同比": fill_jan(prof["industrial_profit_ytd_yoy"]),
    "PPI同比": monthly(ppi),
    "制造业PMI(3月均)": monthly(act["pmi_manufacturing"]).rolling(3).mean(),
    "10年国债收益率": yld.resample("ME").last(),
})
MQ = M.resample("QE").last().diff().loc["2009-12-31":"2026-06-30"]          # 季内变化
sd = pd.read_csv(OUT / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
rq = (1 + sd).groupby(pd.Grouper(freq="QE")).prod() - 1
SX = (np.log1p(rq[STYLES]).sub(np.log1p(rq["bench"]), axis=0)).loc["2010-03-31":"2026-06-30"]

EXPECT = {("银行体系总资产同比", "lvd"): 1, ("大型银行总资产同比", "lvd"): 1, ("出口同比(3月均)", "micro"): 1, ("M1同比", "micro"): 1,
          ("社融存量同比", "micro"): 1, ("制造业PMI(3月均)", "valq"): 1, ("社零同比(3月均)", "valq"): 1, ("工业利润累计同比", "valq"): 1,
          ("10年国债收益率", "growth"): -1, ("M1减M2剪刀差", "growth"): 1}
rows = []
for v in MQ.columns:
    for s in STYLES:
        for k in KS:
            d = pd.concat([SX[s].rename("s"), MQ[v].shift(-k).rename("m")], axis=1).dropna()
            r = d.s.corr(d.m)
            t = r * np.sqrt((len(d) - 2) / (1 - r * r))
            h = [d.loc[:"2017"].s.corr(d.loc[:"2017"].m), d.loc["2018":].s.corr(d.loc["2018":].m)]
            rows.append({"macro": v, "style": s, "k": k, "n": len(d), "corr": r, "t": t, "corr_h1": h[0], "corr_h2": h[1],
                         "expected": EXPECT.get((v, s), 0)})
T = pd.DataFrame(rows)
T.to_csv(OUT / "r2e_lead_lag.csv", index=False, encoding="utf-8")
res = {"sample_quarters": int(SX.shape[0]), "luck_baseline_per_k": round(48 * 0.0455, 1), "by_k": {}}
for k in KS:
    g = T[T.k == k]
    e = g[g.expected != 0]
    stable = g[(g.t.abs() >= 2) & (np.sign(g.corr_h1) == np.sign(g.corr_h2))]
    res["by_k"][str(k)] = {
        "含义": {-1: "宏观领先市场一个季度", 0: "同期", 1: "市场领先宏观一个季度", 2: "市场领先宏观两个季度"}[k],
        "显著个数(|t|≥2)": int((g.t.abs() >= 2).sum()), "显著且前后两段同号": int(len(stable)),
        "预登记10组_方向对": int((np.sign(e["corr"]) == e.expected).sum()), "预登记10组_显著且方向对": int(((np.sign(e["corr"]) == e.expected) & (e.t.abs() >= 2)).sum()),
        "显著清单": [{"宏观": r.macro, "风格": CN[r["style"]], "相关": round(r["corr"], 2), "t": round(r.t, 2), "前半": round(r.corr_h1, 2), "后半": round(r.corr_h2, 2)}
                 for _, r in g[g.t.abs() >= 2].sort_values("t", key=abs, ascending=False).iterrows()]}
# 每个预登记映射在四个 k 下的相关
res["预登记映射"] = [{"宏观": v, "风格": CN[s], "预期": "+" if sg > 0 else "−",
                  **{f"k={k}": round(float(T[(T.macro == v) & (T["style"] == s) & (T.k == k)]["corr"].iloc[0]), 2) for k in KS}} for (v, s), sg in EXPECT.items()]
(OUT / "r2e_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
for k, v in res["by_k"].items():
    print(f"\n== k={k} {v['含义']}: 显著 {v['显著个数(|t|≥2)']} (同号 {v['显著且前后两段同号']}), 预登记方向对 {v['预登记10组_方向对']}/10, 显著 {v['预登记10组_显著且方向对']}/10")
    for x in v["显著清单"]:
        print("   ", x)
print("\n预登记映射:")
print(pd.DataFrame(res["预登记映射"]).to_string(index=False))
for k in (0, 1):
    print(f"\n相关系数矩阵 k={k}:")
    print(T[T.k == k].pivot(index="macro", columns="style", values="corr").round(2)[STYLES].rename(columns=CN).to_string())
