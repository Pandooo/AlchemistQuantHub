#!/usr/bin/env python3
"""v0334 空头组归因 + 等权重算。输出 JSON 供本地可视化。

回答: G01 的 -40% 是真信号还是少数极端标的贡献 (r3 曾出现 83% 来自污染标的)。
"""
import json
import numpy as np, pandas as pd
from pathlib import Path
D=("factor/panyue/us_abcm_research/rounds/r3/results/stage1_diagnostic"
   "/h1020_rank_equal_v0334/rank_equal/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019/group_diagnostics")
RNG=np.random.RandomState(0); NB=2000
def rho(v):
    r=pd.Series(v).rank().to_numpy(); return float(np.corrcoef(r,np.arange(len(v),dtype=float))[0,1])
def navs(mem,w):
    o={}
    for g,gr in mem.groupby("group"):
        r=gr.groupby("period_id").apply(lambda x:(x[w]/x[w].sum()*x["asset_return"]).sum(),include_groups=False)
        o[g]=r
    return pd.DataFrame(o).sort_index()
out={}
for mode in ["hold_short","hold_long"]:
    mem=pd.read_parquet(f"{D}/{mode}/membership.parquet")
    mem["eq"]=1.0
    res={}
    for lab,w in [("logcap","executed_weight"),("equal","eq")]:
        R=navs(mem,w); arr=R.to_numpy(); nav=(1+arr).prod(axis=0)
        bs_s=[];bs_r=[]
        for _ in range(NB):
            ix=RNG.randint(0,len(arr),len(arr)); nv=(1+arr[ix]).prod(axis=0)
            bs_s.append(nv[-1]-nv[0]); bs_r.append(rho(nv))
        res[lab]={"nav":[round(float(x),4) for x in nav],
                  "spread":round(float(nav[-1]-nav[0]),4),
                  "spread_ci":[round(float(np.percentile(bs_s,2.5)),4),round(float(np.percentile(bs_s,97.5)),4)],
                  "rho":round(rho(nav),4),
                  "rho_ci":[round(float(np.percentile(bs_r,2.5)),4),round(float(np.percentile(bs_r,97.5)),4)],
                  "nav_series":{g:[round(float(x),4) for x in (1+R[g]).cumprod()] for g in ["G01","G10","G20"]}}
    # G01 / G20 归因 (现行 logcap 权重)
    mem["contrib"]=mem["executed_weight"]*mem["asset_return"]
    attrib={}
    for g in ["G01","G20"]:
        sub=mem[mem.group==g].copy()
        tot=float(sub["contrib"].sum())
        top=sub.reindex(sub["contrib"].abs().sort_values(ascending=False).index).head(10)
        # 逐期剔除贡献最大的 k 只后重算该组净值
        drops={}
        for k in [1,3,5,10]:
            keep=sub.copy()
            idx=keep.groupby("period_id")["contrib"].apply(
                lambda s: s.abs().sort_values(ascending=False).head(k).index.tolist())
            drop=set(i for lst in idx for i in lst)
            kk=keep.drop(index=list(drop))
            r=kk.groupby("period_id").apply(
                lambda x:(x["executed_weight"]/x["executed_weight"].sum()*x["asset_return"]).sum(),
                include_groups=False)
            drops[f"drop_top{k}"]=round(float((1+r).prod()),4)
        attrib[g]={"total_contrib":round(tot,4),
            "n_names":int(sub["symbol"].nunique()),
            "top5_share":round(float(top.head(5)["contrib"].sum()/tot*100),1) if tot!=0 else None,
            "top10_share":round(float(top["contrib"].sum()/tot*100),1) if tot!=0 else None,
            "nav_after_drop":drops,
            "top10":[{"symbol":str(r.symbol),"date":str(r.signal_date)[:10],
                      "ret":round(float(r.asset_return),4),"w":round(float(r.executed_weight),4),
                      "contrib":round(float(r.contrib),4),"cap":float(r.market_cap),
                      "entry_close":round(float(r.entry_close),3)} for r in top.itertuples()]}
    res["attrib"]=attrib
    res["meta"]={"periods":int(mem.period_id.nunique()),
                 "eligible_med":int(mem.groupby("period_id").size().median())}
    out[mode]=res
print(json.dumps(out,separators=(",",":")))
