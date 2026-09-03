#!/usr/bin/env python3
"""v0334 三段评价: 学习 / 泛化 / 结果。分组一律带 bootstrap 95% CI (SPEC 0.3.34 判据)。"""
import json, glob
import numpy as np, pandas as pd
B="factor/panyue/us_abcm_research/rounds/r3"
K=f"{B}/checkpoints/stage1_diagnostic/h1020_rank_equal_v0334/rank_equal/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019"
D=f"{B}/results/stage1_diagnostic/h1020_rank_equal_v0334/rank_equal/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019"
rs=[json.loads(l) for l in open(f"{K}/seed_990203.epoch_metrics.jsonl")]
e=rs[-1]["early_stop"]; bi=e["best_epoch"]-1
V=lambda r,k: r["validation"].get(k, float("nan"))
ser=lambda k: np.array([V(r,k) for r in rs])
ep=np.arange(1,len(rs)+1)
def sp(a):
    r1=pd.Series(a).rank().to_numpy(); r2=pd.Series(ep).rank().to_numpy()
    return float(np.corrcoef(r1,r2)[0,1])

print("═"*70); print("一 · 学习能力"); print("═"*70)
print(f"  epochs={len(rs)}  best@{e['best_epoch']}  patience_limit={e['patience_limit']} (跑满触发)")
for k,lab in [("total","验证 total"),("mse","验证 mse"),("rsq","验证 rsq")]:
    a=ser(k); print(f"  {lab:<12} ep1={a[0]:.4f} best={a[bi]:.4f} 末={a[-1]:.4f}  ρ(ep)={sp(a):+.3f}")
tr=np.array([r["train"]["total"] for r in rs])
print(f"  {'训练 total':<12} ep1={tr[0]:.4f} best={tr[bi]:.4f} 末={tr[-1]:.4f}  ρ(ep)={sp(tr):+.3f}")
r2=ser("faithful_r2"); pl=r2[30:]
print(f"\n  早停 R²(rank): ep1={r2[0]:.5f} best={r2[bi]:.5f} 末={r2[-1]:.5f}  ρ(ep)={sp(r2):+.3f}")
print(f"  平台期(ep31+): mean={pl.mean():.5f} std={pl.std():.5f} 极差={pl.max()-pl.min():.5f}")
print(f"  best 高于平台均值 {(r2[bi]-pl.mean())/pl.std():.2f} 个标准差")
g=np.array([r["gradient"]["preclip_mean"] for r in rs])
print(f"  梯度 preclip 均值: ep1={g[0]:.3f} 末={g[-1]:.3f} ρ(ep)={sp(g):+.3f}  clip率={rs[-1]['gradient']['clip_rate']:.3f}")

print("\n"+"═"*70); print("二 · 泛化能力 (240 日量级判据)"); print("═"*70)
ai,ri=ser("r2_alpha_incr"),ser("r2_risk_incr")
ao,ro=ser("r2_alpha_only"),ser("r2_risk_only")
print(f"  α 增量  ep1={ai[0]:.5f} best={ai[bi]:.5f} 末={ai[-1]:.5f}  ρ(ep)={sp(ai):+.3f}   ← v0333 全候选锁 0.0011–0.0022 且 ρ<0")
print(f"  risk增量 ep1={ri[0]:.5f} best={ri[bi]:.5f} 末={ri[-1]:.5f}  ρ(ep)={sp(ri):+.3f}")
print(f"  α 单独  best={ao[bi]:.5f}    risk 单独 best={ro[bi]:.5f}")
print(f"  α 占联合 R² 比例 (best) = {100*ai[bi]/r2[bi]:.2f}%   risk/α 增量倍数 = {ri[bi]/ai[bi]:.1f}x")
for k,lab in [("alpha_ic_long","IC_long(raw旁路)"),("alpha_rankic_long","RankIC_long"),
              ("alpha_ic_short","IC_short"),("alpha_rankic_short","RankIC_short")]:
    a=ser(k); a=a[np.isfinite(a)]
    t=a.mean()/(a.std(ddof=1)/np.sqrt(len(a)))
    print(f"  {lab:<18} 全程均值={a.mean():+.5f} std={a.std():.5f} t={t:+.2f} (n={len(a)} epoch)")
d=json.load(open(f"{D}/diagnostic_summary_seed_990203.json"))
ps=d["per_seed"]["990203"]
print(f"\n  2019 OOS 诊断:")
for k,v in ps.items():
    if isinstance(v,dict) and "mean" in v:
        print(f"    {k:<22} mean={v['mean']:+.5f} median={v.get('median',float('nan')):+.5f} "
              f"pos_rate={v.get('positive_rate',float('nan')):.3f} valid_days={v.get('valid_days','-')}")

print("\n"+"═"*70); print("三 · 结果评价 (分组, 费后, 带 bootstrap 95% CI)"); print("═"*70)
RNG=np.random.RandomState(0); NB=2000
def rho(v):
    r=pd.Series(v).rank().to_numpy(); return float(np.corrcoef(r,np.arange(len(v),dtype=float))[0,1])
gs=json.load(open(f"{D}/group_diagnostics/summary.json"))["mode_summaries"]
for mode in ["hold_short","hold_long"]:
    if mode not in gs: continue
    m=gs[mode]
    R=pd.read_parquet(f"{D}/group_diagnostics/{mode}/group_returns.parquet")
    arr=R.to_numpy(); n=len(arr)
    bs_r=[];bs_s=[];bs_l=[]
    for _ in range(NB):
        ix=RNG.randint(0,n,n); nav=(1+arr[ix]).prod(axis=0)
        bs_r.append(rho(nav)); bs_s.append(nav[-1]-nav[0]); bs_l.append(nav[-1])
    nav=(1+arr).prod(axis=0)
    q=lambda a:f"[{np.percentile(a,2.5):+.3f},{np.percentile(a,97.5):+.3f}]"
    print(f"\n  [{mode}]  {m['event_count']} 期  换手={m['total_long_short_turnover']:.1f}  "
          f"eligible={m['eligible_count_min']}~{m['eligible_count_max']}")
    print(f"    G01={nav[0]:.4f}  G20={nav[-1]:.4f}  多空净值={m['final_long_short_nav']:.4f}")
    print(f"    价差 G20-G01 = {nav[-1]-nav[0]:+.4f}  CI{q(bs_s)}  {'显著' if np.percentile(bs_s,2.5)>0 else '跨0'}")
    print(f"    G20 净值     = {nav[-1]:.4f}  CI{q(bs_l)}")
    print(f"    单调性 ρ     = {rho(nav):+.3f}  CI{q(bs_r)}  SE={np.std(bs_r):.3f}  {'显著' if np.percentile(bs_r,2.5)>0 else '跨0'}")
