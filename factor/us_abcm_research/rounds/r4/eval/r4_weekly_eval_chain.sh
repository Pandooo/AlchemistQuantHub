set -u
cd /Volumes/panyue_ssd/Projects/AlchemistQuantHub
S=/private/tmp/claude-501/-Volumes-panyue-ssd-Projects-AlchemistQuantHub/40b7a4d5-ec0a-49a6-8c6c-48e4eeae5508/scratchpad
P=factor/panyue/us_abcm_research/rounds/r4/cache/pack_us_abcm_weekly_r4_ohlcv_ohlc4_liq1m.pt
W=factor/panyue/us_abcm_research/rounds/r4/results/stage1_serving/us_abcm_weekly_r4_ohlcv_ohlc4_liq1m
until [ -f "$P" ] && [ $(find $W -name '*_score.parquet' | wc -l) -ge 21 ]; do sleep 60; done
s1=$(stat -f %z "$P"); sleep 90; s2=$(stat -f %z "$P"); while [ "$s1" != "$s2" ]; do s1=$s2; sleep 60; s2=$(stat -f %z "$P"); done
echo "== weekly 回拉完成 $(date): scores $(find $W -name '*_score.parquet' | wc -l), pack $(du -h $P | cut -f1)"
echo "== r4 raw eval (含 r4 weekly) $(date)"
sed -e 's/^R4D = RR\/"r4\/results\/stage1_serving\/us_abcm_daily_r4_ohlcv_ohlc4_liq1m"/R4D = RR\/"r4\/results\/stage1_serving\/us_abcm_daily_r4_ohlcv_ohlc4_liq1m"; R4W = RR\/"r4\/results\/stage1_serving\/us_abcm_weekly_r4_ohlcv_ohlc4_liq1m"/' -e 's/^for name, root in (("r4 daily", R4D), ("r3 daily", R3D), ("r3 weekly", R3W)):/for name, root in (("r4 daily", R4D), ("r4 weekly", R4W), ("r3 daily", R3D), ("r3 weekly", R3W)):/' -e 's/OUT\/"daily_alpha_mean_r4.parquet"); scores\["r3 daily"\]/OUT\/"daily_alpha_mean_r4.parquet"); scores["r4 weekly"].to_parquet(OUT\/"weekly_alpha_mean_r4.parquet"); scores["r3 daily"]/' $S/r4_raw_eval.py > $S/r4_raw_eval_w.py
.venv/bin/python $S/r4_raw_eval_w.py 2>&1 | grep -vE "Warning|^\s*$"
echo "== H1/H2 (含 r4 weekly) $(date)"; .venv/bin/python $S/hyp_h1h2_eval.py 2>&1 | grep -vE "Warning|^\s*$"
OUT=factor/panyue/us_abcm_research/rounds/r4/eval
echo "== 八池五相位 r4 weekly vs r3 weekly $(date)"; .venv/bin/python $S/phase_eval_scores.py "r4weekly=$OUT/weekly_alpha_mean_r4.parquet" 2>&1 | grep -vE "Warning|mean = np|^\s*$"
echo "== 月末 Top20/Top10 七池 (r4 weekly raw) $(date)"
US_ABCM_ROUND=r3 .venv/bin/python factor/panyue/us_abcm_research/exploration/multi_universe_daily.py --score-parquet $OUT/weekly_alpha_mean_r4.parquet --top-n 20 --output-dir factor/panyue/us_abcm_research/rounds/r4/multi_universe_me_weeklyraw_top20 --score-desc "r4 流动性域 weekly alpha_mean" 2>&1 | grep -vE "Warning|^\s*$" | tail -n 9
US_ABCM_ROUND=r3 .venv/bin/python factor/panyue/us_abcm_research/exploration/multi_universe_daily.py --score-parquet $OUT/weekly_alpha_mean_r4.parquet --top-n 10 --output-dir factor/panyue/us_abcm_research/rounds/r4/multi_universe_me_weeklyraw_top10 --score-desc "r4 流动性域 weekly alpha_mean" 2>&1 | grep -vE "Warning|^\s*$" | tail -n 9
echo "== chain done $(date)"
