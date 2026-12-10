#!/usr/bin/env python3
"""判据可靠性检验: 对分组单调性 rho 与价差做 bootstrap, 量化抽样不确定性。

动机: 中盘 rho 是事后按市值三分档挑出来的单一数字, 20 个点的 Spearman、
每档仅 1/3 标的。它到底能不能区分 0.899 与 0.776? 用重采样期数回答。
"""
import numpy as np, pandas as pd, os
from pathlib import Path
B="factor/panyue/us_abcm_research/rounds/r3/results/stage1_diagnostic/h10_ablation_v0333"
RNG=np.random.RandomState(0); NB=1000

def rho(vals):
    r=pd.Series(vals).rank().to_numpy(); ix=np.arange(len(vals),dtype=float)
    return float(np.corrcoef(r,ix)[0,1])

def group_nav(mem, w="executed_weight"):
    o={}
    for g,gr in mem.groupby("group"):
        r=gr.groupby("period_id").apply(lambda x:(x[w]/x[w].sum()*x["asset_return"]).sum(),include_groups=False)
        o[g]=r
    return pd.DataFrame(o).sort_index()          # period x 20组

def boot(R):
    """重采样 period, 返回 (rho 分布, 价差分布)"""
    n=len(R); rs=[]; sp=[]
    arr=R.to_numpy()
    for _ in range(NB):
        idx=RNG.randint(0,n,n)
        nav=(1+arr[idx]).prod(axis=0)
        rs.append(rho(nav)); sp.append(nav[-1]-nav[0])
    return np.array(rs), np.array(sp)

rows=[]
for c in sorted(os.listdir(B)):
    p=Path(B)/c/"us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019/group_diagnostics/hold_short/membership.parquet"
    if not p.exists(): continue
    mem=pd.read_parquet(p)
    # 全样本
    R=group_nav(mem); r_all,s_all=boot(R)
    nav=(1+R.to_numpy()).prod(axis=0)
    # 中盘档
    mem["b"]=mem.groupby("period_id")["market_cap"].transform(
        lambda s: pd.qcut(s.rank(method="first"),3,labels=["S","M","L"]))
    Rm=group_nav(mem[mem.b=="M"]); r_mid,_=boot(Rm)
    navm=(1+Rm.to_numpy()).prod(axis=0)
    rows.append({"候选":c,
        "全样本ρ":round(rho(nav),3),
        "全ρ 95%CI":f"[{np.percentile(r_all,2.5):+.2f},{np.percentile(r_all,97.5):+.2f}]",
        "全ρ标准误":round(r_all.std(),3),
        "中盘ρ":round(rho(navm),3),
        "中盘ρ 95%CI":f"[{np.percentile(r_mid,2.5):+.2f},{np.percentile(r_mid,97.5):+.2f}]",
        "中盘ρ标准误":round(r_mid.std(),3),
        "价差":round(nav[-1]-nav[0],3),
        "价差 95%CI":f"[{np.percentile(s_all,2.5):+.2f},{np.percentile(s_all,97.5):+.2f}]"})
d=pd.DataFrame(rows).set_index("候选")
pd.set_option("display.width",260)
print(d.to_string())
print(f"\n中盘ρ 标准误均值 = {d['中盘ρ标准误'].mean():.3f}   全样本ρ 标准误均值 = {d['全ρ标准误'].mean():.3f}")
print(f"中盘ρ 跨候选极差 = {d['中盘ρ'].max()-d['中盘ρ'].min():.3f}")
