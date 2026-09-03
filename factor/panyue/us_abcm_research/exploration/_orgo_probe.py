#!/usr/bin/env python3
"""ORGO 市值错误溯源: 是 FMP provider 原值错, 还是修复层/价格层引入。"""
import pandas as pd, numpy as np
from pathlib import Path
from quant_core.data.adapter import MatrixAdapter
ad=MatrixAdapter(Path(".data/matrix"))
def wide(f):
    o=f.copy()
    if isinstance(o.index,pd.MultiIndex):
        lv="biz_date" if "biz_date" in o.index.names else o.index.names[-1]
        o.index=pd.to_datetime(o.index.get_level_values(lv))
    else: o.index=pd.to_datetime(o.index)
    o.index=o.index.normalize(); o=o[~o.index.duplicated(keep="last")].sort_index()
    o.columns=o.columns.astype(str); return o
S="ORGO"
raw=wide(ad.get_matrix("fmp_us_acs_mkt_cap_1d_market_cap",T="2019-12-31"))
rep=wide(ad.get_matrix("fmp_us_acs_mkt_cap_1d_market_cap_repaired",T="2019-12-31"))
nom=wide(ad.get_matrix("fmp_us_acs_eod_nominal_1d_close",T="2019-12-31"))
adj=wide(ad.get_matrix("fmp_us_acs_eod_1d_close_cash_total_return_adj",T="2019-12-31"))
df=pd.DataFrame({"cap_provider_raw":raw.get(S),"cap_repaired":rep.get(S),
                 "nominal_close":nom.get(S),"adj_close":adj.get(S)}).loc["2018-11-01":"2019-12-31"]
df["implied_shares_raw"]=df.cap_provider_raw/df.nominal_close
df["implied_shares_rep"]=df.cap_repaired/df.nominal_close
print("=== ORGO 逐月抽样 (2018-11 ~ 2019-12) ===")
m=df.resample("MS").first().dropna(how="all")
pd.set_option("display.width",220); pd.set_option("display.float_format",lambda x:f"{x:,.4g}")
print(m.to_string())
print("\n=== 关键比对 ===")
print(f"provider 原值 == repaired ?  {np.allclose(df.cap_provider_raw.dropna(), rep.get(S).reindex(df.dropna(subset=['cap_provider_raw']).index).dropna(), equal_nan=True)}")
print(f"cap_provider_raw 中位   = {df.cap_provider_raw.median():,.4g}")
print(f"cap_repaired     中位   = {df.cap_repaired.median():,.4g}")
print(f"nominal_close    中位   = {df.nominal_close.median():,.4g}")
print(f"隐含股本(raw)    中位   = {df.implied_shares_raw.median():,.4g}   ← ORGO 真实约 1.0e8 股")
