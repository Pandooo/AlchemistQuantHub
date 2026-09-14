#!/bin/zsh
# r2 回测重跑 (eval_chain.sh 步骤 2–9): 首跑 --workers 2 时平台子进程绕过 driver, SPEC.7.2.2 两个 dict 未注入 → 净值恒 0;
# driver 已修 (子进程改经 driver), 本脚本用同一 score 重跑全部回测与汇总。score (步骤 1) 不动。
set -o pipefail
cd /Volumes/panyue_ssd/Projects/AlchemistQuantHub || exit 1
P=.venv/bin/python3
RD=factor/panyue/us_cmm_research
R2=$RD/rounds/r2
BT=agent/plugins/public/auto-factor-replicate/skills/backtest/scripts
AL=agent/plugins/public/auto-factor-replicate/skills/align/scripts
DRV="$P $RD/exploration/run_backtest_r1.py --spec-md $RD/SPEC.md --factor-py $RD/exploration/factor.py --workers 2 --max-workers 1"
log() { echo "[rebt $(date +%T)] $*"; }
fail() { log "FAIL: $*"; exit 1; }

log "0 driver 子进程路径自检"
$P - <<'EOF' || fail "driver 自检"
import sys, argparse
from pathlib import Path
sys.path.insert(0, "factor/panyue/us_cmm_research/exploration")
import run_backtest_r1 as d
ns = argparse.Namespace(round_dir="x", spec_md="s", factor_py="f", max_workers=1, user="", factor_name="", backtest_branches="single",
                        target_universe_file="", skip_existing=False, no_charts=False)
for k in ("start","end","universe","ids","rebalance_mode","rebalance_period","entry_lag","n_groups","direction","benchmark","benchmark_field",
          "backtest_universe","fuzzy_rebalance_start","winsorize_sigma","standardize","neutralize_industry","neutralize_size","industry_scheme",
          "industry_field","size_field","min_listing_days","exclude_st","exclude_suspended","exclude_untradeable","close_field","adj_factor_field",
          "tradeable_field","st_field","suspended_field","listed_date_field","engine","constraints","disable_adj_factor","autocorr_lags",
          "long_methods","label_windows","barra_fields","output_items"):
    setattr(ns, k, None)
cmd = d.run_backtest._child_command(ns, "US_CMM_MKT")
assert cmd[1].endswith("run_backtest_r1.py"), cmd[:3]
print("child →", cmd[1])
EOF

log "2/9 标准回测 10 组 (重跑)"
eval $DRV --round-dir $R2 > $R2/logs/run_backtest_10g.log 2>&1 || fail "backtest 10g"
grep -c "注入 market_fields" $R2/logs/run_backtest_10g.log | xargs -I{} echo "  driver 注入行数 (含子进程) = {}"
$P $BT/validate_artifacts.py $R2 --rebalance-period 21 > $R2/logs/validate_artifacts.log 2>&1 || fail "validate_artifacts"

log "3-4/9 附加档 20 组 + 域检验 S&P 500 (并行)"
( eval $DRV --round-dir $R2/eval/n20 --n-groups 20 --no-round-metadata > $R2/logs/run_backtest_20g.log 2>&1 ) & p1=$!
( eval $DRV --round-dir $R2/eval/domains/sp500 --target-universe-file $R2/eval/domains/sp500_member.parquet --no-round-metadata > $R2/logs/bt_sp500.log 2>&1 ) & p2=$!
wait $p1 || fail "backtest 20g"; wait $p2 || fail "bt sp500"

log "5-6/9 域检验 NDX 100 + 相位检验 (并行)"
( eval $DRV --round-dir $R2/eval/domains/ndx100 --target-universe-file $R2/eval/domains/ndx100_member.parquet --no-round-metadata > $R2/logs/bt_ndx100.log 2>&1 ) & p3=$!
( eval $DRV --round-dir $R2/eval/phase --rebalance-mode fixed_interval --fuzzy-rebalance-start true --no-round-metadata > $R2/logs/bt_phase.log 2>&1 ) & p4=$!
wait $p3 || fail "bt ndx100"; wait $p4 || fail "bt phase"

log "7/9 六件套汇总 (含轮次收敛轨迹)"
$P $RD/exploration/analysis_r1.py > $R2/logs/analysis.log 2>&1 || fail "analysis"
log "8/9 论文锚点复算 + 域/相位汇总"
$P $RD/exploration/analysis_anchors_r1.py --title "r2 主线 (κ=1, rank-normal 标签, MSE)" > $R2/logs/anchors.log 2>&1 || fail "anchors"
$P $RD/exploration/analysis_domains_r1.py > $R2/logs/domains_phase.log 2>&1 || fail "domains_phase"
log "9/9 spec_diff"
$P $AL/spec_diff.py $RD --round r2 > $R2/logs/spec_diff.log 2>&1 || log "spec_diff 非零退出 (见日志)"
log "REBT_CHAIN_DONE"
