import json
base="factor/panyue/us_abcm_research/rounds/r3/checkpoints/stage1_diagnostic/h10_early_stop_ab_v0332"
for c in ["h10_equal_r2","h10_logcap_r2"]:
    f=f"{base}/{c}/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019/seed_990203.epoch_metrics.jsonl"
    rs=[json.loads(l) for l in open(f)]
    a,b=rs[0],rs[-1]; e=b["early_stop"]
    print(f"[{c}] 早停指标={e['metric']}")
    for tag,r in (("ep1",a),(f"ep{b['epoch']}",b)):
        v=r["validation"]
        print(f"   {tag:6s} wR2={v['faithful_r2']:.5f}  eq={v['faithful_r2_equal']:.5f}  logcap={v['faithful_r2_logcap']:.5f}  ic_long={v['alpha_ic_long']:+.4f}  rankic={v['alpha_rankic_long']:+.4f}  days={v['effective_days']:.0f}")
    print(f"   best@{e['best_epoch']} ({e['best_faithful_r2']:.5f})  patience={e['patience']}")
