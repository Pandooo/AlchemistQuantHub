import json
K=("factor/panyue/us_abcm_research/rounds/r3/checkpoints/stage1_diagnostic"
   "/h1020_rank_equal_v0334/rank_equal/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019")
rs=[json.loads(l) for l in open(f"{K}/seed_990203.epoch_metrics.jsonl")]
R=lambda f:[round(f(r),6) for r in rs]
print(json.dumps({
 "best":rs[-1]["early_stop"]["best_epoch"],
 "trL":R(lambda r:r["train"]["total"]), "vaL":R(lambda r:r["validation"]["total"]),
 "r2":R(lambda r:r["validation"]["faithful_r2"]),
 "ai":R(lambda r:r["validation"]["r2_alpha_incr"]),
 "ri":R(lambda r:r["validation"]["r2_risk_incr"]),
 "ao":R(lambda r:r["validation"]["r2_alpha_only"]),
 "ic":R(lambda r:r["validation"]["alpha_ic_long"]),
 "ric":R(lambda r:r["validation"]["alpha_rankic_long"]),
},separators=(",",":")))
