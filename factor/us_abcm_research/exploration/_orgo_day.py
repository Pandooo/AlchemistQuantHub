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
rep=wide(ad.get_matrix("fmp_us_acs_mkt_cap_1d_market_cap_repaired",T="2019-12-31"))
adj=wide(ad.get_matrix("fmp_us_acs_eod_1d_close_cash_total_return_adj",T="2019-12-31"))
nom=wide(ad.get_matrix("fmp_us_acs_eod_nominal_1d_close",T="2019-12-31"))
print("=== matrix 上 ORGO 2019-01-10 ~ 01-25 ===")
w=pd.DataFrame({"cap_rep":rep.get("ORGO"),"adj":adj.get("ORGO"),"nom":nom.get("ORGO")}).loc["2019-01-10":"2019-01-25"]
pd.set_option("display.float_format",lambda x:f"{x:,.4g}")
print(w.to_string())
print("\n=== v0334 pack 里 ORGO 同期 ===")
import torch
p=torch.load("factor/panyue/us_abcm_research/rounds/r3/cache/h1020_rank_equal_v0334/lookback_30/pack_us_abcm_daily_r3_ohlcv_ohlc4_ex_atri.pt",map_location="cpu",weights_only=False)
d=pd.DatetimeIndex(pd.to_datetime(p["dates"])).normalize()
sy=list(np.asarray(p["symbols"]).astype(str))
if "ORGO" in sy:
    j=sy.index("ORGO")
    m=(d>=pd.Timestamp("2019-01-10"))&(d<=pd.Timestamp("2019-01-25"))
    print(pd.DataFrame({"close_adj":np.asarray(p["close_adj"])[m,j],
                        "market_cap":np.asarray(p["market_cap"])[m,j],
                        "identity_support":np.asarray(p["identity_support"])[m,j]},
                       index=d[m]).to_string())
else:
    print("ORGO 不在 pack 轴上")
