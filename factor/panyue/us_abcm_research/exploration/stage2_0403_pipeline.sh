#!/bin/bash
# SPEC 0.4.3 Stage-2 跨路径融合流水线 (daily serving 回收到本地之后执行, 全部本地 CPU)
#
#   A. 跨路径 192 特征: 短树 (月更) + 长树 (年更), pooled (0.4.2 口径)
#   B. daily 单路 96 特征对照: 短树 + 长树
#   C. 三方合成比例扫描: A 用 raw=dual (两路径 rank 等权) 与 raw=weekly 各扫一遍; B 用 raw=daily
#      每遍 = 0.1 粗扫 66 点 + w_raw≥0.75 内 0.05 细扫 21 点 (与 0.4.1/0.4.2 同判据)
#   D. 选点后 (人工读地形, 不自动取首行): --materialize → multi_universe_backtest → charts → report
#
# 用法: bash stage2_0403_pipeline.sh {trees|sweeps|all}   (D 步单独手工执行, 需先读扫描地形定比例)
set -euo pipefail
cd "$(dirname "$0")/../../../.."           # 仓库根
PY=.venv/bin/python
EX=factor/panyue/us_abcm_research/exploration
O=factor/panyue/us_abcm_research/rounds/r3/stage2_tree
LOGS=logs/runs; mkdir -p "$LOGS"
COMMON="--output-dir $O --label cs_zscore --domain all_market --horizon 20 --num-leaves 31"
PHASE="${1:-all}"

trees() {
  echo "== A. 跨路径 192 特征 =="
  $PY -u $EX/tree_stage2.py fit $COMMON --paths daily,weekly --feat-dtype float16 --mode monthly --tag xpath_h20_L31 \
      2>&1 | grep -vE "Warning" | tee "$LOGS/tree_xpath_short.log" | grep -E "特征|训了|树分数"
  $PY -u $EX/tree_stage2.py fit $COMMON --paths daily,weekly --feat-dtype float16 --mode annual --train-years 1 --tag xpath_long_y1 \
      2>&1 | grep -vE "Warning" | tee "$LOGS/tree_xpath_long.log" | grep -E "特征|训了|树分数"
  echo "== B. daily 单路 96 特征对照 =="
  $PY -u $EX/tree_stage2.py fit $COMMON --paths daily --mode monthly --tag daily_h20_L31 \
      2>&1 | grep -vE "Warning" | tee "$LOGS/tree_daily_short.log" | grep -E "特征|训了|树分数"
  $PY -u $EX/tree_stage2.py fit $COMMON --paths daily --mode annual --train-years 1 --tag daily_long_y1 \
      2>&1 | grep -vE "Warning" | tee "$LOGS/tree_daily_long.log" | grep -E "特征|训了|树分数"
}

sweep_pair() {  # $1=tag $2=short $3=long $4=raw-mode
  $PY -u $EX/blend_sweep.py --output-dir "$O/blend_sweep_$1" --short "$2" --long "$3" --raw-mode "$4" --step-size 0.1 \
      > "$LOGS/blend_sweep_$1.log" 2>&1
  $PY -u $EX/blend_sweep.py --output-dir "$O/blend_sweep_$1_fine" --short "$2" --long "$3" --raw-mode "$4" --step-size 0.05 --w-raw-min 0.75 \
      > "$LOGS/blend_sweep_$1_fine.log" 2>&1
  echo "-- $1 (raw=$4) 两域同正前 5 --"; grep -A6 "两域同正" "$LOGS/blend_sweep_$1.log" | tail -5
}

sweeps() {
  XS=$O/tree_score_all_market_cs_zscore_h20_xpath_h20_L31.parquet; XL=$O/tree_score_all_market_cs_zscore_h20_xpath_long_y1.parquet
  DS=$O/tree_score_all_market_cs_zscore_h20_daily_h20_L31.parquet; DL=$O/tree_score_all_market_cs_zscore_h20_daily_long_y1.parquet
  echo "== C. 比例扫描 =="
  sweep_pair xpath_dual   "$XS" "$XL" dual
  sweep_pair xpath_weekly "$XS" "$XL" weekly
  sweep_pair daily_only   "$DS" "$DL" daily
}

case "$PHASE" in
  trees) trees ;;
  sweeps) sweeps ;;
  all) trees; sweeps ;;
  *) echo "用法: $0 {trees|sweeps|all}"; exit 2 ;;
esac
echo "== 完成 $(date +%H:%M) —— 下一步人工读地形定比例, 再 --materialize + multi_universe_backtest =="
