import json,glob,os
base="factor/panyue/us_abcm_research/rounds/r3/checkpoints/stage1_diagnostic/h10_ablation_v0333"
print(f"{'候选':<13}{'ep':>4}{'联合R2':>9}{'α增量':>9}{'risk增量':>10}{'α单独':>9}{'risk单独':>10}")
print("-"*64)
for c in sorted(os.listdir(base)) if os.path.isdir(base) else []:
    f=f"{base}/{c}/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019/seed_990203.epoch_metrics.jsonl"
    if not os.path.exists(f): continue
    rs=[json.loads(l) for l in open(f)]
    for tag,r in (("ep1",rs[0]),(f"ep{len(rs)}",rs[-1])):
        v=r["validation"]
        print(f"{c if tag=='ep1' else '':<13}{tag:>4}{v['faithful_r2']:>9.4f}{v.get('r2_alpha_incr',float('nan')):>9.4f}"
              f"{v.get('r2_risk_incr',float('nan')):>10.4f}{v.get('r2_alpha_only',float('nan')):>9.4f}{v.get('r2_risk_only',float('nan')):>10.4f}")
