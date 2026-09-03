import json, glob, os
B="factor/panyue/us_abcm_research/rounds/r3"
S=f"{B}/checkpoints/stage1_diagnostic/h1020_rank_equal_v0334/rank_equal/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019"
L=sorted(glob.glob(f"{B}/logs/rank_equal_v0334_h20_*/pack_verification_lb30.json"))
if L:
    d=json.load(open(L[-1])); a=d["identity_interval_audit"]; u=d["universe_audit"]
    print(f"pack: symbols={d['symbol_count']} selected={u['selected_symbols']} "
          f"excl_observed={len(u['research_excluded_observed'])}")
    print(f"  supported_stock_days={a['supported_stock_days']:,} / total={a['total_stock_days']:,} "
          f"({100*a['supported_stock_days']/a['total_stock_days']:.1f}%)")
    print(f"  universe_screen={a.get('universe_screen')}")
f=f"{S}/seed_990203.epoch_metrics.jsonl"
if os.path.exists(f):
    rs=[json.loads(l) for l in open(f)]
    print(f"\nepochs={len(rs)}  早停指标={rs[-1]['early_stop']['metric']}")
    hdr=f"{'ep':>3} {'trL':>7} {'valL':>7} {'R2(rank)':>9} {'eqR2':>7} {'lcR2':>7} {'aR2i':>7} {'rR2i':>7} {'IC':>8} {'RankIC':>8} {'days':>5} {'pat':>4}"
    print(hdr); print("-"*len(hdr))
    for r in rs if len(rs)<=14 else rs[:5]+rs[-8:]:
        v=r["validation"]; e=r["early_stop"]
        print(f"{r['epoch']:3d} {r['train']['total']:7.4f} {v['total']:7.4f} {v['faithful_r2']:9.5f} "
              f"{v['faithful_r2_equal']:7.5f} {v['faithful_r2_logcap']:7.4f} "
              f"{v.get('r2_alpha_incr',float('nan')):7.5f} {v.get('r2_risk_incr',float('nan')):7.5f} "
              f"{v['alpha_ic_long']:+8.5f} {v['alpha_rankic_long']:+8.5f} {v['effective_days']:5.0f} {e['patience']:4d}")
    print(f"\nbest@{rs[-1]['early_stop']['best_epoch']} = {rs[-1]['early_stop']['best_faithful_r2']:.5f}")
