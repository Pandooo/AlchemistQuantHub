"""r1 宏观假设检验 (SPEC.4.1: H1–H3; H4 需个股财务, 在 r2 脚本里做)。

只读 matrix (MatrixAdapter); 假设检验按报告期对齐 (经济时点), 不是交易信号, 不用可见日。
输出: rounds/r1/results/{r1_summary.json, r1_series_monthly.csv, r1_series_quarterly.csv, r1_leadlag.csv}
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.tsa.stattools import grangercausalitytests

from quant_core.matrix import MatrixAdapter

warnings.filterwarnings("ignore")
OUT = Path(__file__).resolve().parents[1] / "rounds" / "r1" / "results"
OUT.mkdir(parents=True, exist_ok=True)
A = MatrixAdapter()
START = "2005-01-31"
COVID = ("2020-01-31", "2021-06-30")   # 疫情冲击 + 基数效应区间, 稳健性对照时剔除


def load(name: str) -> pd.DataFrame:
    df = A.get_matrix(f"mkt_cn_macro_edb_{name}")
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df.sort_index()
    return df[~df.index.duplicated(keep="last")]


def fill_jan(s: pd.Series) -> pd.Series:
    """1–2 月合并发布的同比: 1 月缺失时用 2 月值回填; 有 1 月值的 (出口等) 1–2 月取均值消春节错位。"""
    s = s.copy().asfreq("ME")
    for y in sorted(set(s.index.year)):
        j, f = pd.Timestamp(y, 1, 31), pd.Timestamp(y, 2, 1) + pd.offsets.MonthEnd(0)
        if j in s.index and f in s.index:
            if pd.isna(s[j]) and pd.notna(s[f]):
                s[j] = s[f]
            elif pd.notna(s[j]) and pd.notna(s[f]):
                s[j] = s[f] = (s[j] + s[f]) / 2
    return s


def leadlag(x: pd.Series, y: pd.Series, lags: range) -> pd.Series:
    """corr(x_{t-k}, y_t): k>0 表示 x 领先 y k 期。"""
    return pd.Series({k: x.shift(k).corr(y) for k in lags})


def granger_p(cause: pd.Series, effect: pd.Series, lag: int) -> float:
    d = pd.concat([effect, cause], axis=1).dropna()
    if len(d) < lag * 6:
        return float("nan")
    return float(grangercausalitytests(d.values, [lag], verbose=False)[lag][0]["ssr_ftest"][1])


def ols_hac(y: pd.Series, X: pd.DataFrame, maxlags: int) -> dict:
    d = pd.concat([y.rename("y"), X], axis=1).dropna()
    m = sm.OLS(d["y"], sm.add_constant(d[X.columns])).fit(cov_type="HAC", cov_kwds={"maxlags": maxlags})
    return {"n": int(len(d)), "r2": round(float(m.rsquared), 3),
            "coef": {k: round(float(v), 3) for k, v in m.params.items()},
            "t": {k: round(float(v), 2) for k, v in m.tvalues.items()}}


def ex_covid(s):
    return s[(s.index < COVID[0]) | (s.index > COVID[1])]


act, cred, prof = load("activity_1m_indicator"), load("credit_1m_indicator"), load("profit_1m_indicator")
odc, bank, pboc = load("odc_bs_1m_indicator"), load("bank_assets_1m_indicator"), load("pboc_bs_1m_indicator")
gdp, lev = load("gdp_1q_indicator"), load("leverage_1q_indicator")
ppi = load("ppi_yoy")["CN"]

m = pd.DataFrame({
    "retail_yoy": fill_jan(act["retail_sales_yoy"]),
    "exports_yoy": fill_jan(act["exports_yoy"]),
    "fai_ytd_yoy": fill_jan(act["fai_ytd_yoy"]),
    "ip_yoy": fill_jan(act["industrial_output_yoy"]),
    "loan_yoy": cred["loan_balance_yoy"].asfreq("ME"),
    "m2_yoy": cred["m2_yoy"].asfreq("ME"),
    "m1_yoy": cred["m1_yoy"].asfreq("ME"),
    "household_deposit_yoy": cred["household_deposits"].asfreq("ME").pct_change(12) * 100,
    "household_loan_12m": cred["new_loans_household"].asfreq("ME").rolling(12).sum(),
    "odc_assets_yoy": odc["total_assets"].asfreq("ME").pct_change(12) * 100,
    "odc_claims_gov_yoy": odc["claims_on_government"].asfreq("ME").pct_change(12) * 100,
    "odc_claims_corp_yoy": odc["claims_on_nonfin_corp"].asfreq("ME").pct_change(12) * 100,
    "odc_claims_hh_yoy": odc["claims_on_households"].asfreq("ME").pct_change(12) * 100,
    "pboc_assets_yoy": pboc["total_assets"].asfreq("ME").pct_change(12) * 100,
    "profit_ytd_yoy": fill_jan(prof["industrial_profit_ytd_yoy"]),
    "consumer_conf": prof["consumer_confidence"].asfreq("ME"),
    "ppi_yoy": ppi.asfreq("ME"),
    "pmi": act["pmi_manufacturing"].asfreq("ME"),
}).loc[START:]
# 出口累计同比口径 (与利润累计同比同口径): 年内累计出口额同比
ex = act["exports"].asfreq("ME")
ex_ytd = ex.groupby(ex.index.year).cumsum()
m["exports_ytd_yoy"] = (ex_ytd / ex_ytd.shift(12) - 1).mul(100).reindex(m.index)
rs = act["retail_sales"].asfreq("ME")
m.to_csv(OUT / "r1_series_monthly.csv", encoding="utf-8")

q = pd.DataFrame({
    "nominal_gdp_yoy": gdp["nominal_gdp"].pct_change(4) * 100,
    "real_gdp_yoy": gdp["real_gdp_yoy"],
    "all_banks_yoy": bank["all_banks_yoy"].asfreq("ME").resample("QE").last(),
    "large_banks_yoy": bank["large_banks_yoy"].asfreq("ME").resample("QE").last(),
    "odc_assets_yoy": m["odc_assets_yoy"].resample("QE").last(),
    "pboc_assets_yoy": m["pboc_assets_yoy"].resample("QE").last(),
    "loan_yoy": m["loan_yoy"].resample("QE").last(),
    "m2_yoy": m["m2_yoy"].resample("QE").last(),
    "retail_yoy": m["retail_yoy"].resample("QE").mean(),
    "exports_yoy": m["exports_yoy"].resample("QE").mean(),
    "fai_ytd_yoy": m["fai_ytd_yoy"].resample("QE").last(),
    "household_deposit_yoy": m["household_deposit_yoy"].resample("QE").last(),
    "lev_household": lev["household"], "lev_corp": lev["nonfin_corp"], "lev_gov": lev["government"],
})
inc, con = gdp["disposable_income_ytd"], gdp["consumption_expenditure_ytd"]


def ytd_to_q(s):
    s = s.dropna()
    d = s.groupby(s.index.year).diff()
    return d.fillna(s[s.index.quarter == 1])


inc_q, con_q = ytd_to_q(inc), ytd_to_q(con)
q["consumption_propensity_4q"] = (con_q.rolling(4).sum() / inc_q.rolling(4).sum()).mul(100)
q["income_yoy"] = inc_q.rolling(4).sum().pct_change(4) * 100
q = q.loc[START:]
q.to_csv(OUT / "r1_series_quarterly.csv", encoding="utf-8")

res: dict = {"sample": {"monthly": [str(m.index.min().date()), str(m.index.max().date())],
                        "quarterly": [str(q.index.min().date()), str(q.index.max().date())],
                        "covid_excluded_window": list(COVID)}}

# ── H1 消费是结果 ───────────────────────────────────────────────
h1 = {"leadlag_monthly": {}, "granger_monthly": {}, "leadlag_quarterly": {}, "granger_quarterly": {}}
rows = []
for drv in ["exports_yoy", "fai_ytd_yoy", "loan_yoy", "m2_yoy", "ip_yoy"]:
    for tag, mm in [("full", m), ("ex_covid", m.pipe(ex_covid))]:
        ll = leadlag(mm[drv], mm["retail_yoy"], range(-12, 13))
        k = int(ll.abs().idxmax())
        h1["leadlag_monthly"][f"{drv}|{tag}"] = {"best_lead_months": k, "corr_at_best": round(float(ll[k]), 3),
                                                 "corr_lag0": round(float(ll[0]), 3)}
        for kk, v in ll.items():
            rows.append({"test": "H1", "driver": drv, "target": "retail_yoy", "sample": tag, "lead": kk, "corr": v})
    for lag in (3, 6):
        for tag, mm in [("full", m), ("ex_covid", m.pipe(ex_covid))]:
            h1["granger_monthly"][f"{drv}|lag{lag}|{tag}"] = {
                "driver_to_consumption_p": round(granger_p(mm[drv].diff(), mm["retail_yoy"].diff(), lag), 4),
                "consumption_to_driver_p": round(granger_p(mm["retail_yoy"].diff(), mm[drv].diff(), lag), 4)}
for drv in ["nominal_gdp_yoy", "income_yoy", "all_banks_yoy"]:
    for tag, qq in [("full", q), ("ex_covid", q.pipe(ex_covid))]:
        ll = leadlag(qq[drv], qq["retail_yoy"], range(-4, 5))
        k = int(ll.abs().idxmax())
        h1["leadlag_quarterly"][f"{drv}|{tag}"] = {"best_lead_quarters": k, "corr_at_best": round(float(ll[k]), 3),
                                                   "corr_lag0": round(float(ll[0]), 3)}
        h1["granger_quarterly"][f"{drv}|lag2|{tag}"] = {
            "driver_to_consumption_p": round(granger_p(qq[drv].diff(), qq["retail_yoy"].diff(), 2), 4),
            "consumption_to_driver_p": round(granger_p(qq["retail_yoy"].diff(), qq[drv].diff(), 2), 4)}
# 「预期差则存钱」: 消费倾向、住户存款增速 与 名义增长 / 消费者信心
h1["saving_behavior"] = {
    "corr(消费倾向_4季, 名义GDP同比)": round(float(q["consumption_propensity_4q"].corr(q["nominal_gdp_yoy"])), 3),
    "corr(消费倾向_4季, 名义GDP同比)|ex_covid": round(float(ex_covid(q)["consumption_propensity_4q"].corr(ex_covid(q)["nominal_gdp_yoy"])), 3),
    "corr(住户存款同比, 名义GDP同比)": round(float(q["household_deposit_yoy"].corr(q["nominal_gdp_yoy"])), 3),
    "corr(住户存款同比, 消费者信心)_月": round(float(m["household_deposit_yoy"].corr(m["consumer_conf"])), 3),
    "corr(住户存款同比, 社零同比)_月": round(float(m["household_deposit_yoy"].corr(m["retail_yoy"])), 3),
    "corr(Δ住户存款同比, Δ社零同比)_季": round(float(q["household_deposit_yoy"].diff().corr(q["retail_yoy"].diff())), 3),
    "消费倾向_起止": [round(float(q["consumption_propensity_4q"].dropna().iloc[0]), 1), round(float(q["consumption_propensity_4q"].dropna().iloc[-1]), 1)],
}
res["H1"] = h1

# ── H2 银行扩表 ≈ 增长 ───────────────────────────────────────────
h2 = {"leadlag": {}, "subsample": {}, "elasticity": {}, "levels": {}}
for drv in ["odc_assets_yoy", "all_banks_yoy", "large_banks_yoy", "pboc_assets_yoy", "loan_yoy", "m2_yoy"]:
    for tag, qq in [("full", q), ("ex_covid", q.pipe(ex_covid))]:
        ll = leadlag(qq[drv], qq["nominal_gdp_yoy"], range(-4, 5))
        k = int(ll.abs().idxmax())
        h2["leadlag"][f"{drv}|{tag}"] = {"best_lead_quarters": k, "corr_at_best": round(float(ll[k]), 3),
                                         "corr_lag0": round(float(ll[0]), 3)}
        for kk, v in ll.items():
            rows.append({"test": "H2", "driver": drv, "target": "nominal_gdp_yoy", "sample": tag, "lead": kk, "corr": v})
    for tag, (a, b) in {"2005-2016": ("2005", "2016"), "2017-2026": ("2017", "2026")}.items():
        qq = q.loc[a:b]
        best = max(range(0, 5), key=lambda k: abs(qq[drv].shift(k).corr(qq["nominal_gdp_yoy"])))
        h2["subsample"][f"{drv}|{tag}"] = {"corr_lag0": round(float(qq[drv].corr(qq["nominal_gdp_yoy"])), 3),
                                           "best_lead_0to4": best,
                                           "corr_at_best": round(float(qq[drv].shift(best).corr(qq["nominal_gdp_yoy"])), 3)}
    h2["elasticity"][drv] = ols_hac(q["nominal_gdp_yoy"], q[[drv]], 4)
    h2["levels"][drv] = {"mean_2005_2016": round(float(q.loc["2005":"2016", drv].mean()), 2),
                         "mean_2017_2026": round(float(q.loc["2017":"2026", drv].mean()), 2)}
h2["levels"]["nominal_gdp_yoy"] = {"mean_2005_2016": round(float(q.loc["2005":"2016", "nominal_gdp_yoy"].mean()), 2),
                                   "mean_2017_2026": round(float(q.loc["2017":"2026", "nominal_gdp_yoy"].mean()), 2)}
h2["fai_link"] = {"corr(银行业总资产同比, 固定资产投资累计同比)": round(float(q["all_banks_yoy"].corr(q["fai_ytd_yoy"])), 3),
                  "corr(贷款余额同比, 固定资产投资累计同比)": round(float(q["loan_yoy"].corr(q["fai_ytd_yoy"])), 3)}
# 银行体系资产端构成 (谁在加杠杆): 对政府 / 企业 / 居民债权占总资产比
comp = pd.DataFrame({k: odc[c] / odc["total_assets"] * 100 for k, c in
                     {"gov": "claims_on_government", "corp": "claims_on_nonfin_corp", "household": "claims_on_households",
                      "interbank": "claims_on_banks", "nonbank": "claims_on_nonbank_fin"}.items()}).dropna()
h2["odc_asset_mix_pct"] = {str(d.date()): {k: round(float(v), 1) for k, v in comp.loc[d].items()}
                           for d in [comp.index[comp.index >= "2010-12-31"][0], comp.index[comp.index >= "2016-12-31"][0],
                                     comp.index[comp.index >= "2021-12-31"][0], comp.index[-1]]}
comp.to_csv(OUT / "r1_odc_asset_mix.csv", encoding="utf-8")
res["H2"] = h2

# ── H3 出口 → 企业盈利 ─────────────────────────────────────────
h3 = {}
mm = m.copy()
mm["retail_ytd_yoy"] = mm["retail_yoy"].groupby(mm.index.year).expanding().mean().droplevel(0)
mm["ppi_ytd"] = mm["ppi_yoy"].groupby(mm.index.year).expanding().mean().droplevel(0)
for tag, d in [("full", mm), ("ex_covid", mm.pipe(ex_covid))]:
    h3[f"profit~exports|{tag}"] = ols_hac(d["profit_ytd_yoy"], d[["exports_ytd_yoy"]], 12)
    h3[f"profit~retail|{tag}"] = ols_hac(d["profit_ytd_yoy"], d[["retail_ytd_yoy"]], 12)
    h3[f"profit~ppi|{tag}"] = ols_hac(d["profit_ytd_yoy"], d[["ppi_ytd"]], 12)
    h3[f"profit~exports+ppi|{tag}"] = ols_hac(d["profit_ytd_yoy"], d[["exports_ytd_yoy", "ppi_ytd"]], 12)
    h3[f"profit~retail+ppi|{tag}"] = ols_hac(d["profit_ytd_yoy"], d[["retail_ytd_yoy", "ppi_ytd"]], 12)
    h3[f"profit~exports+retail+ppi|{tag}"] = ols_hac(d["profit_ytd_yoy"], d[["exports_ytd_yoy", "retail_ytd_yoy", "ppi_ytd"]], 12)
for tag, (a, b) in {"2005-2016": ("2005", "2016"), "2017-2026": ("2017", "2026")}.items():
    h3[f"profit~exports+retail+ppi|{tag}"] = ols_hac(mm.loc[a:b, "profit_ytd_yoy"], mm.loc[a:b, ["exports_ytd_yoy", "retail_ytd_yoy", "ppi_ytd"]], 12)
ll = leadlag(m["exports_yoy"], m["ppi_yoy"], range(-12, 13))
h3["exports_vs_ppi_leadlag"] = {"best_lead_months": int(ll.abs().idxmax()), "corr_at_best": round(float(ll[ll.abs().idxmax()]), 3)}
h3["export_share"] = "出口额/名义GDP 需汇率换算, 留待落地阶段接入汇率序列后补"
res["H3"] = h3

pd.DataFrame(rows).to_csv(OUT / "r1_leadlag.csv", index=False, encoding="utf-8")
(OUT / "r1_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=1))
