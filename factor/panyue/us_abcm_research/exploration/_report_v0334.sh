#!/usr/bin/env bash
set -euo pipefail
cd /lakebase/panyue/aqh
R=factor/panyue/us_abcm_research/rounds/r3
L=$(ls -td $R/logs/rank_equal_v0334_h20_*/ | head -1)
K=$R/checkpoints/stage1_diagnostic/h1020_rank_equal_v0334/rank_equal/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019
D=$R/results/stage1_diagnostic/h1020_rank_equal_v0334/rank_equal/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019
.venv/bin/python3 factor/panyue/us_abcm_research/exploration/render_common_cap_training_report.py \
  --epoch-metrics "$K/seed_990203.epoch_metrics.jsonl" --checkpoint "$K/seed_990203.pt" \
  --diagnostic-summary "$D/diagnostic_summary_seed_990203.json" --group-root "$D/group_diagnostics" \
  --pack-verification "$L/pack_verification_lb30.json" --environment "$L/environment.txt" \
  --seed 990203 --output "$D/rank_equal_v0334_report.html"
echo "REPORT_OK $D/rank_equal_v0334_report.html"
