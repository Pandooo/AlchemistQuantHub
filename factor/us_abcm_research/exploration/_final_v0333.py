import json, os
import numpy as np, pandas as pd
B="factor/panyue/us_abcm_research/rounds/r3"
AB=f"{B}/checkpoints/stage1_diagnostic/h10_ablation_v0333"
RS=f"{B}/results/stage1_diagnostic/h10_ablation_v0333"
rows=[]
for c in sorted(os.listdir(AB)):
    f=f"{AB}/{c}/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019/seed_990203.epoch_metrics.jsonl"
    if not os.path.exists(f): continue
    rs=[json.loads(l) for l in open(f)]
    e=rs[-1]["early_stop"]; bi=e["best_epoch"]-1
    v=rs[bi]["validation"]; v1=rs[0]["validation"]
    r={"候选":c,"ep":len(rs),"best":e["best_epoch"],
       "联合R2":v["faithful_r2"],"α增量":v.get("r2_alpha_incr"),"risk增量":v.get("r2_risk_incr"),
       "α增量Δ":v.get("r2_alpha_incr",0)-v1.get("r2_alpha_incr",0),
       "IC":v["alpha_ic_long"],"RankIC":v["alpha_rankic_long"]}
    # 分组
    g=f"{RS}/{c}/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019/group_diagnostics/summary.json"
    if os.path.exists(g):
        gs=json.load(open(g))["mode_summaries"]
        for m,tag in [("hold_short","5d"),("hold_long","10d")]:
            if m in gs: r[f"价差{tag}"]=gs[m]["g20_minus_g01_final_nav"]; r[f"多空{tag}"]=gs[m]["final_long_short_nav"]
    # 中盘单调性
    p=f"{RS}/{c}/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019/group_diagnostics/hold_short/membership.parquet"
    if os.path.exists(p):
        mem=pd.read_parquet(p)
        mem["b"]=mem.groupby("period_id")["market_cap"].transform(lambda s: pd.qcut(s.rank(method="first"),3,labels=["S","M","L"]))
        sub=mem[mem.b=="M"]; o={}
        for gg,gr in sub.groupby("group"):
            rr=gr.groupby("period_id").apply(lambda x:(x["executed_weight"]/x["executed_weight"].sum()*x["asset_return"]).sum(),include_groups=False)
            o[gg]=float((1+rr).prod())
        n=pd.Series(o).sort_index()
        if len(n)>=18:
            rk=pd.Series(n.values).rank().to_numpy(); ix=np.arange(len(n),dtype=float)
            r["中盘ρ"]=float(np.corrcoef(rk,ix)[0,1])
    rows.append(r)
d=pd.DataFrame(rows).set_index("候选")
pd.set_option("display.width",250)
print(d.round(4).to_string())
