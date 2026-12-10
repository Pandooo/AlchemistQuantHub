import numpy as np, pandas as pd
from pathlib import Path
S=Path("factor/panyue/us_abcm_research/rounds/r3/results/stage1_diagnostic/h10_early_stop_ab_v0332")
for c in ["h10_equal_r2","h10_logcap_r2"]:
    for m in ["hold_short","hold_long"]:
        p=S/c/"us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019/group_diagnostics"/m/"membership.parquet"
        mem=pd.read_parquet(p)
        mem["eq"]=1.0; mem["cap"]=mem["market_cap"]; mem["sq"]=np.sqrt(mem["market_cap"])
        def nav(w):
            o={}
            for g,gr in mem.groupby("group"):
                r=gr.groupby("period_id").apply(lambda x:(x[w]/x[w].sum()*x["asset_return"]).sum(),include_groups=False)
                o[g]=float((1+r).prod())
            return pd.Series(o).sort_index()
        rk=pd.Series(range(20))
        row=[]
        for lab,w in [("现行log1p","executed_weight"),("等权","eq"),("sqrt市值","sq"),("线性市值","cap")]:
            n=nav(w); rho=pd.Series(n.values).corr(rk,method="spearman")
            row.append(f"{lab}: 价差={n['G20']-n['G01']:+.4f} ρ={rho:+.3f}")
        print(f"[{c} {m}] " + " | ".join(row))
        # 市值三分档内的单调性
        mem["cap_b"]=mem.groupby("period_id")["market_cap"].transform(lambda s: pd.qcut(s.rank(method='first'),3,labels=["小","中","大"]))
        out=[]
        for b in ["小","中","大"]:
            sub=mem[mem.cap_b==b]
            o={}
            for g,gr in sub.groupby("group"):
                if len(gr)<50: continue
                r=gr.groupby("period_id").apply(lambda x:(x["executed_weight"]/x["executed_weight"].sum()*x["asset_return"]).sum(),include_groups=False)
                o[g]=float((1+r).prod())
            n=pd.Series(o).sort_index()
            if len(n)>=18:
                rho=pd.Series(n.values).corr(pd.Series(range(len(n))),method="spearman")
                out.append(f"{b}盘 价差={n.iloc[-1]-n.iloc[0]:+.4f} ρ={rho:+.3f}")
        print("        分档: " + " | ".join(out))
