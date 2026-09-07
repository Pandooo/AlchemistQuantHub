set -u
cd /Volumes/panyue_ssd/Projects/AlchemistQuantHub
S=/private/tmp/claude-501/-Volumes-panyue-ssd-Projects-AlchemistQuantHub/40b7a4d5-ec0a-49a6-8c6c-48e4eeae5508/scratchpad
until grep -q "== local:" $S/pull_daily.log; do sleep 30; done
echo "== pull done: $(tail -n 1 $S/pull_daily.log)"
n=$(find factor/panyue/us_abcm_research/rounds/r4/results -path '*daily*' -name '*_score.parquet' | wc -l); echo "daily score 本地 $n (期望 24)"
echo "== IC 评估 $(date)"; .venv/bin/python $S/r4_raw_eval.py 2>&1 | grep -vE "Warning|^\s*$"
OUT=factor/panyue/us_abcm_research/rounds/r4/eval
echo "== 月末 Top20 七池 (r4 daily raw) $(date)"; US_ABCM_ROUND=r3 .venv/bin/python factor/panyue/us_abcm_research/exploration/multi_universe_daily.py --score-parquet $OUT/daily_alpha_mean_r4.parquet --top-n 20 --output-dir factor/panyue/us_abcm_research/rounds/r4/multi_universe_me_dailyraw_top20 --score-desc "r4 流动性域 daily alpha_mean (3 seed 均值)" 2>&1 | grep -vE "Warning|^\s*$" | tail -n 12
echo "== 月末 Top10 七池 (r4 daily raw) $(date)"; US_ABCM_ROUND=r3 .venv/bin/python factor/panyue/us_abcm_research/exploration/multi_universe_daily.py --score-parquet $OUT/daily_alpha_mean_r4.parquet --top-n 10 --output-dir factor/panyue/us_abcm_research/rounds/r4/multi_universe_me_dailyraw_top10 --score-desc "r4 流动性域 daily alpha_mean (3 seed 均值)" 2>&1 | grep -vE "Warning|^\s*$" | tail -n 12
echo "== 八池 Top20/Top10 五相位 (r4 daily vs r3 daily) $(date)"; .venv/bin/python $S/phase_eval_scores.py "r4daily=$OUT/daily_alpha_mean_r4.parquet" "r3daily=$OUT/daily_alpha_mean_r3.parquet" 2>&1 | grep -vE "Warning|mean = np|^\s*$"
echo "== chain done $(date)"
