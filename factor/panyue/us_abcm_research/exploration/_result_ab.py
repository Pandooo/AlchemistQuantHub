import json
from pathlib import Path
S=Path("factor/panyue/us_abcm_research/rounds/r3")
for c in ["h10_equal_r2","h10_logcap_r2"]:
    K=S/f"checkpoints/stage1_diagnostic/h10_early_stop_ab_v0332/{c}/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019"
    D=S/f"results/stage1_diagnostic/h10_early_stop_ab_v0332/{c}/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019"
    rs=[json.loads(l) for l in open(K/"seed_990203.epoch_metrics.jsonl")]
    e=rs[-1]["early_stop"]; b=rs[e["best_epoch"]-1]["validation"]; a=rs[0]["validation"]
    print(f"### {c}  epochs={len(rs)}  best@{e['best_epoch']}")
    print(f"  ep1   eq={a['faithful_r2_equal']:.5f} logcap={a['faithful_r2_logcap']:.5f} ic={a['alpha_ic_long']:+.4f} ric={a['alpha_rankic_long']:+.4f} trainL={rs[0]['train']['total']:.4f} valL={a['total']:.4f}")
    print(f"  best  eq={b['faithful_r2_equal']:.5f} logcap={b['faithful_r2_logcap']:.5f} ic={b['alpha_ic_long']:+.4f} ric={b['alpha_rankic_long']:+.4f} trainL={rs[e['best_epoch']-1]['train']['total']:.4f} valL={b['total']:.4f}")
    d=json.loads((D/"diagnostic_summary_seed_990203.json").read_text())
    ag=d["aggregation"]
    print(f"  2019 OOS: R2={d['per_seed']['990203']['oos_r2']['mean']:.5f} eqR2={d['per_seed']['990203'].get('oos_r2_equal_weight',{}).get('mean',float('nan')):.5f} IC={ag['ic_long']['mean']:.5f} pos_rate={ag['ic_long']['positive_rate']:.3f}")
    g=json.loads((D/"group_diagnostics/summary.json").read_text())
    for m,v in g["mode_summaries"].items():
        print(f"  [{m}] G01={v['final_group_nav']['G01']:.4f} G20={v['final_group_nav']['G20']:.4f} 多空={v['final_long_short_nav']:.4f} 价差={v['g20_minus_g01_final_nav']:+.4f} 换手={v['total_long_short_turnover']:.1f}")
