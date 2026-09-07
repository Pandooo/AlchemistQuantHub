#!/bin/bash
# SPEC 0.4.5 Stage-2 树超参消融 (用户 2026-09-05: "消融一下树的一些超参")
#
# 基线 = 64 特征 (daily+weekly 各 32, 逐 seed 按下标等权聚合 --seed-agg mean), 短树 12 月滚动 / 长树 Y-1,
#        31 叶 / min_leaf 500 / lr 0.05 / 150 轮 / colsample 0.7 / subsample 0.7 / L2 1.0 (= tree_stage2.LGB_PARAMS)。
# OFAT: 每个变体只改一个参数, 其余回基线; 每变体训 短树 + 长树 两棵。三条 lane 并行 (float16 特征 1.6 GB/进程)。
# 评估用 tree_ablation_eval.py (单独用 + 与 weekly raw 的固定权重合成, 两域)。
#
# 用法: bash stage2_tree_ablation.sh            # 全部变体
#       bash stage2_tree_ablation.sh L15 lr002   # 指定变体
set -uo pipefail
cd "$(dirname "$0")/../../../.."
PY=.venv/bin/python; EX=factor/panyue/us_abcm_research/exploration
O=factor/panyue/us_abcm_research/rounds/r3/stage2_tree; LOGS=logs/runs/tree_ablation; mkdir -p "$LOGS"
BASE="--output-dir $O --label cs_zscore --domain all_market --horizon 20 --paths daily,weekly --feat-dtype float16 --seed-agg mean"

# 变体名 → 额外参数 (短树与长树共用; train-months 只影响短树)
declare -A V=(
  [L15]="--num-leaves 15"
  [L63]="--num-leaves 63"
  [minleaf2000]="--num-leaves 31 --min-leaf 2000"
  [minleaf5000]="--num-leaves 31 --min-leaf 5000"
  [rounds50]="--num-leaves 31 --rounds 50"
  [rounds300]="--num-leaves 31 --rounds 300"
  [lr002]="--num-leaves 31 --lr 0.02"
  [train24]="--num-leaves 31 --train-months 24"
  [train36]="--num-leaves 31 --train-months 36"
  [colsample04]="--num-leaves 31 --colsample 0.4"
  [l2_10]="--num-leaves 31 --lambda-l2 10"
  [matched]="--num-leaves 31 --seed-agg matched"
  [alpha96]="--num-leaves 31 --seed-agg none --heads alpha"
)
ORDER=(alpha96 L15 L63 minleaf2000 minleaf5000 rounds50 rounds300 lr002 train24 train36 colsample04 l2_10 matched)
[ $# -gt 0 ] && ORDER=("$@")

run_variant() {  # $1 = 变体名
  local name="$1"; local extra="${V[$name]}"
  # --seed-agg matched 覆盖 BASE 里的 mean (argparse 取最后一个)
  $PY -u $EX/tree_stage2.py fit $BASE $extra --mode monthly --tag "abl_${name}_short" > "$LOGS/${name}_short.log" 2>&1
  $PY -u $EX/tree_stage2.py fit $BASE $extra --mode annual --train-years 1 --tag "abl_${name}_long" > "$LOGS/${name}_long.log" 2>&1
  echo "$(date +%H:%M) $name 完成 ($(grep -c '树分数' "$LOGS/${name}_short.log" "$LOGS/${name}_long.log" | awk -F: '{s+=$2} END{print s}')/2 棵)"
}

echo "开始 $(date +%H:%M): ${#ORDER[@]} 个变体, 3 lane 并行"
i=0
for name in "${ORDER[@]}"; do
  run_variant "$name" &
  i=$((i+1)); if (( i % 3 == 0 )); then wait; fi
done
wait
echo "全部完成 $(date +%H:%M)"
ls $O/tree_score_all_market_cs_zscore_h20_abl_*.parquet | wc -l | xargs -I{} echo "产物 {} 个 (期望 $(( ${#ORDER[@]} * 2 )))"
grep -l "Traceback" $LOGS/*.log 2>/dev/null && echo "★ 上述变体有报错" || echo "无报错"
