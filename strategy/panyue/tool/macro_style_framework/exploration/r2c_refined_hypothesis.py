"""r2c 用户 2026-11-23 追加的修正假设 (SPEC.1 H2'/H5):

H2' 低波红利对应的是国家资产负债表的变动, 不是 GDP 的变动; 国家资产负债表与增长之间不是线性关系。
H5  长周期 GDP 由多种风格 (各自的宏观驱动) 共同解释, 而非单一风格。

季度频率; 宏观按报告期对齐 (检验经济关系, 非交易信号)。风格指数用 r2 的日收益文件。
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

from quant_core.matrix import MatrixAdapter

warnings.filterwarnings("ignore")
BASE = Path(__file__).resolve().parents[1] / "rounds"
OUT = BASE / "r2" / "results"
A = MatrixAdapter()
STYLES = ["lvd", "micro", "valq", "growth"]
CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长"}


def load(name):
    df = A.get_matrix(f"mkt_cn_macro_edb_{name}")
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df.sort_index()
    return df[~df.index.duplicated(keep="last")]


def qlast(s):
    return s.dropna().asfreq("ME").resample("QE").last()


odc, bank, pboc, act, gdp = (load(n) for n in ("odc_bs_1m_indicator", "bank_assets_1m_indicator", "pboc_bs_1m_indicator",
                                               "activity_1m_indicator", "gdp_1q_indicator"))
yoy = lambda s: s.dropna().asfreq("ME").pct_change(12) * 100  # noqa: E731
state = odc["total_assets"].add(pboc["total_assets"], fill_value=np.nan)
Q = pd.DataFrame({
    "名义GDP同比": gdp["nominal_gdp"].pct_change(4) * 100,
    "银行体系总资产同比": qlast(yoy(odc["total_assets"])),
    "大型银行总资产同比": qlast(bank["large_banks_yoy"]),
    "央行加银行体系总资产同比": qlast(yoy(state)),
    "银行对政府债权同比": qlast(yoy(odc["claims_on_government"])),
    "银行对企业债权同比": qlast(yoy(odc["claims_on_nonfin_corp"])),
    "银行对居民债权同比": qlast(yoy(odc["claims_on_households"])),
    "出口同比": act["exports_yoy"].dropna().asfreq("ME").resample("QE").mean(),
    "社零同比": act["retail_sales_yoy"].dropna().asfreq("ME").resample("QE").mean(),
}).loc["2009-12-31":"2026-06-30"]
Q["超额扩表(银行体系-名义GDP)"] = Q["银行体系总资产同比"] - Q["名义GDP同比"]
Q["超额扩表(大型银行-名义GDP)"] = Q["大型银行总资产同比"] - Q["名义GDP同比"]

sd = pd.read_csv(OUT / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
rq = (1 + sd).groupby(pd.Grouper(freq="QE")).prod() - 1
exq = rq[STYLES].sub(rq["bench"], axis=0)
ex4 = (1 + rq[STYLES]).rolling(4).apply(np.prod, raw=True).sub((1 + rq["bench"]).rolling(4).apply(np.prod, raw=True), axis=0)
abs4 = (1 + rq[STYLES]).rolling(4).apply(np.prod, raw=True) - 1

res = {}
# ── H2' (1): 低波红利滚动一年超额 对 各宏观量 (水平与一年变化) 的相关, 同期与宏观领先 1–2 季 ──
macro_vars = ["名义GDP同比", "银行体系总资产同比", "大型银行总资产同比", "央行加银行体系总资产同比", "银行对政府债权同比",
              "超额扩表(银行体系-名义GDP)", "超额扩表(大型银行-名义GDP)"]
tab = []
for v in macro_vars:
    for form, x in (("水平", Q[v]), ("一年变化", Q[v].diff(4))):
        row = {"宏观量": v, "形式": form}
        for s in STYLES:
            row[CN[s]] = round(float(x.corr(ex4[s])), 2)
        row["低波红利_宏观领先2季"] = round(float(x.shift(2).corr(ex4["lvd"])), 2)
        row["低波红利_前半段"] = round(float(x.loc[:"2017"].corr(ex4["lvd"].loc[:"2017"])), 2)
        row["低波红利_后半段"] = round(float(x.loc["2018":].corr(ex4["lvd"].loc["2018":])), 2)
        tab.append(row)
T1 = pd.DataFrame(tab)
T1.to_csv(OUT / "r2c_lvd_vs_balance_sheet.csv", index=False, encoding="utf-8")
res["H2p_corr_table"] = T1.to_dict("records")


def ols(y, X, lags=4):
    d = pd.concat([y.rename("y"), X], axis=1).dropna()
    m = sm.OLS(d["y"], sm.add_constant(d[X.columns])).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return {"n": int(len(d)), "r2": round(float(m.rsquared), 3), "adj_r2": round(float(m.rsquared_adj), 3),
            "coef": {k: round(float(v), 3) for k, v in m.params.items() if k != "const"},
            "t": {k: round(float(v), 2) for k, v in m.tvalues.items() if k != "const"}}


# 赛马: 低波红利一年超额 ~ 超额扩表 vs 名义增长 (同一回归)
res["H2p_horse_race"] = {
    "仅名义GDP同比": ols(ex4["lvd"] * 100, Q[["名义GDP同比"]]),
    "仅超额扩表(大型银行)": ols(ex4["lvd"] * 100, Q[["超额扩表(大型银行-名义GDP)"]]),
    "仅超额扩表(银行体系)": ols(ex4["lvd"] * 100, Q[["超额扩表(银行体系-名义GDP)"]]),
    "名义GDP同比 + 大型银行总资产同比": ols(ex4["lvd"] * 100, Q[["名义GDP同比", "大型银行总资产同比"]]),
    "名义GDP同比 + 银行对政府债权同比": ols(ex4["lvd"] * 100, Q[["名义GDP同比", "银行对政府债权同比"]]),
}
# ── H2' (2): 扩表与增长的关系是否分段 (非线性) ──
nl = {}
for v in ("大型银行总资产同比", "银行体系总资产同比", "银行对政府债权同比"):
    full = load("gdp_1q_indicator")
    g = (full["nominal_gdp"].pct_change(4) * 100).loc["2005":]
    x = {"大型银行总资产同比": qlast(bank["large_banks_yoy"]), "银行体系总资产同比": qlast(yoy(odc["total_assets"])),
         "银行对政府债权同比": qlast(yoy(odc["claims_on_government"]))}[v].loc["2005":]
    d = pd.concat([x.rename("x"), g.rename("g")], axis=1).dropna()
    seg = {}
    for tag, sub in (("名义增长≥10%", d[d.g >= 10]), ("名义增长<10%", d[d.g < 10]), ("2005-2016", d.loc[:"2016"]), ("2017-2026", d.loc["2017":])):
        if len(sub) > 8:
            b = np.polyfit(sub.g, sub.x, 1)[0]
            seg[tag] = {"n": int(len(sub)), "slope_扩表对增长": round(float(b), 2), "corr": round(float(sub.x.corr(sub.g)), 2)}
    q2 = sm.OLS(d.x, sm.add_constant(pd.DataFrame({"g": d.g, "g2": d.g ** 2}))).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
    seg["二次项"] = {"coef_g2": round(float(q2.params["g2"]), 3), "t_g2": round(float(q2.tvalues["g2"]), 2)}
    nl[v] = seg
res["H2p_nonlinearity"] = nl

# ── H5: 名义增长由多个风格的宏观驱动共同解释 ──
G = Q["名义GDP同比"]
drivers = pd.DataFrame({"扩表(银行体系总资产同比, 领先3季)": Q["银行体系总资产同比"].shift(3), "出口同比": Q["出口同比"], "社零同比": Q["社零同比"]})
h5 = {"单变量": {c: ols(G, drivers[[c]]) for c in drivers.columns}, "三者联合": ols(G, drivers),
      "扩表+出口": ols(G, drivers.iloc[:, :2])}
ex_c = lambda s: s[(s.index < "2020-01-31") | (s.index > "2021-06-30")]  # noqa: E731
h5["三者联合_剔除疫情"] = ols(ex_c(G), drivers.loc[ex_c(G).index])
h5["单变量_剔除疫情"] = {c: ols(ex_c(G), drivers.loc[ex_c(G).index, [c]]) for c in drivers.columns}
# 风格收益版: 各风格滚动一年绝对收益 (领先 2 季) 对名义增长
sr = abs4.shift(2) * 100
h5["风格收益版_单变量"] = {CN[s]: ols(G, sr[[s]]) for s in STYLES}
h5["风格收益版_四者联合"] = ols(G, sr[STYLES].rename(columns=CN))
h5["风格超额版_四者联合"] = ols(G, (ex4.shift(2) * 100).rename(columns=CN))
res["H5"] = h5
pd.concat([Q, ex4.add_prefix("ex4_"), abs4.add_prefix("abs4_")], axis=1).to_csv(OUT / "r2c_quarterly_panel.csv", encoding="utf-8")
(OUT / "r2c_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(T1.to_string(index=False))
for k in ("H2p_horse_race", "H2p_nonlinearity"):
    print(f"\n== {k} ==")
    for a, b in res[k].items():
        print(" ", a, json.dumps(b, ensure_ascii=False))
print("\n== H5 ==")
for a, b in h5.items():
    print(" ", a, json.dumps(b, ensure_ascii=False))
