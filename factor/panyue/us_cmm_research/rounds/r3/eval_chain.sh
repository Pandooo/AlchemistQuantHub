#!/bin/zsh
# us_cmm_research r3 评价链 (三因子: MA 主线 + MKT/SM 对照) (与 r1 同管线同窗口, 只换 rank-normal 标签的 checkpoint):
#   run_factor (score) → 标准回测 10 组 → validate_artifacts → 附加档 20 组 → 域检验 S&P 500 / NDX 100 → 相位检验 (fixed_interval 21 多起点)
#   → pack 路径诊断 / 六件套汇总 / 论文锚点复算 / 域·相位汇总 / spec_diff
# 全部走平台脚本 (run_factor.py / run_backtest.py 经项目 driver 注入 SPEC.7.2.2 两个 dict), 不自写净值。
set -o pipefail
cd /Volumes/panyue_ssd/Projects/AlchemistQuantHub || exit 1
P=.venv/bin/python3
RD=factor/panyue/us_cmm_research
R3=$RD/rounds/r3
BT=agent/plugins/public/auto-factor-replicate/skills/backtest/scripts
AL=agent/plugins/public/auto-factor-replicate/skills/align/scripts
DRV="$P $RD/exploration/run_backtest_r1.py --spec-md $RD/SPEC.md --factor-py $RD/exploration/factor.py --workers 2 --max-workers 1"
log() { echo "[chain $(date +%T)] $*"; }
fail() { log "FAIL: $*"; exit 1; }

log "1/9 run_factor (US_CMM_MA + US_CMM_MKT + US_SM_12_2)"
$P $BT/run_factor.py --factor-py $RD/exploration/factor.py --round-dir $R3 --spec-md $RD/SPEC.md --workers 2 --progress-every 20 --no-post \
    > $R3/logs/run_factor.log 2>&1 || fail "run_factor"

log "2/9 标准回测 10 组"
eval $DRV --round-dir $R3 > $R3/logs/run_backtest_10g.log 2>&1 || fail "backtest 10g"
$P $BT/validate_artifacts.py $R3 --rebalance-period 21 > $R3/logs/validate_artifacts.log 2>&1 || fail "validate_artifacts"

# 附加档 / 域 / 相位: 同一 score, 只换回测参数; 产物放 eval/ 下 (不动 round 主产物与 _metadata)
for sub in eval/n20 eval/domains/sp500 eval/domains/ndx100 eval/phase; do
  for code in US_CMM_MA US_CMM_MKT US_SM_12_2; do
    mkdir -p $R3/$sub/factors/$code
    for f in score.parquet coverage_series.parquet score_params.json score_summary.json; do
      cp -f $R3/factors/$code/$f $R3/$sub/factors/$code/$f
    done
  done
done

log "3/9 附加档 20 组"
eval $DRV --round-dir $R3/eval/n20 --n-groups 20 --no-round-metadata > $R3/logs/run_backtest_20g.log 2>&1 || fail "backtest 20g"
log "4/9 域检验 S&P 500"
eval $DRV --round-dir $R3/eval/domains/sp500 --target-universe-file $R3/eval/domains/sp500_member.parquet --no-round-metadata \
    > $R3/logs/bt_sp500.log 2>&1 || fail "bt sp500"
log "5/9 域检验 NDX 100"
eval $DRV --round-dir $R3/eval/domains/ndx100 --target-universe-file $R3/eval/domains/ndx100_member.parquet --no-round-metadata \
    > $R3/logs/bt_ndx100.log 2>&1 || fail "bt ndx100"
log "6/9 相位检验 fixed_interval 21 多起点"
eval $DRV --round-dir $R3/eval/phase --rebalance-mode fixed_interval --fuzzy-rebalance-start true --no-round-metadata \
    > $R3/logs/bt_phase.log 2>&1 || fail "bt phase"

log "7/9 pack 路径诊断 + 六件套汇总"
$P $RD/exploration/eval_pack_r1.py --variant ma > $R3/logs/eval_pack_ma.log 2>&1 || fail "eval_pack ma"
$P $RD/exploration/eval_pack_r1.py --variant mkt > $R3/logs/eval_pack_mkt.log 2>&1 || fail "eval_pack mkt"
$P $RD/exploration/analysis_r1.py > $R3/logs/analysis.log 2>&1 || fail "analysis"
log "8/9 论文锚点复算 + 域/相位汇总"
$P $RD/exploration/analysis_anchors_r1.py --title "r3 主线 US_CMM_MA (市场+会计 76 特征, 2010 日程)" > $R3/logs/anchors.log 2>&1 || fail "anchors"
$P $RD/exploration/analysis_anchors_r1.py --cmm-code US_CMM_MKT --out $R3/eval/anchors_mkt.md --title "r3 对照 US_CMM_MKT (市场 26 特征, 2010 日程)" > $R3/logs/anchors_mkt.log 2>&1 || fail "anchors mkt"
$P $RD/exploration/analysis_domains_r1.py > $R3/logs/domains_phase.log 2>&1 || fail "domains_phase"
log "9/9 spec_diff"
$P $AL/spec_diff.py $RD --round r3 > $R3/logs/spec_diff.log 2>&1 || log "spec_diff 非零退出 (见日志)"
log "EVAL_CHAIN_DONE"
