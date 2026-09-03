#!/usr/bin/env bash
# US ABCM 0.3.33: 消融集 v0333 on 2×NVIDIA H20。
# 预测窗口冻结 short/long=5/10；早停统一等权 raw R2；逐 epoch 记录 alpha/risk 解释力拆分。
# 结构：共享数据门 -> 按 lookback 分组各建一次 pack -> 8 个候选两两并行(GPU0/GPU1) -> 逐候选出报告。
set -euo pipefail
cd "$(dirname "$0")/../../../.."

EXP=factor/panyue/us_abcm_research/exploration
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
ROUND=factor/panyue/us_abcm_research/rounds/r3
TRAINER="$EXP/train_r1.py"
REPORTER="$EXP/render_common_cap_training_report.py"
DQ_VALIDATOR="$CLOUD/validate_required_matrices.py"
SUITE=h10_ablation_v0333
VARIANT=us_abcm_daily_r3_ohlcv_ohlc4_ex_atri
SEED=990203
CANDIDATES=(${AQH_V0333_CANDIDATES:-ab_wmse_p5 ab_wmse_2 ab_orth_p1 ab_orth_2 ab_heads8 ab_heads24 ab_lb10 ab_lb20})
declare -A LB=([ab_wmse_p5]=30 [ab_wmse_2]=30 [ab_orth_p1]=30 [ab_orth_2]=30 \
               [ab_heads8]=30 [ab_heads24]=30 [ab_lb10]=10 [ab_lb20]=20 \
               [ab_lb45]=45 [ab_lb60]=60)
declare -A PACK_OWNER=([30]=ab_wmse_p5 [10]=ab_lb10 [20]=ab_lb20 [45]=ab_lb45 [60]=ab_lb60)
# 只为本轮候选实际用到的 lookback 建 pack
LB_NEEDED=$(for c in "${CANDIDATES[@]}"; do echo "${LB[$c]}"; done | sort -un)
RUN_ID=${AQH_V0333_RUN_ID:-$(date +%Y%m%dT%H%M%S)}
LOG=$ROUND/logs/ablation_v0333_h20_$RUN_ID
DQ_REPORT_ROOT="logs/dq_reports/us_abcm_v0333_$RUN_ID"

ck(){ echo "$ROUND/checkpoints/stage1_diagnostic/$SUITE/$1/$VARIANT/2019"; }
dg(){ echo "$ROUND/results/stage1_diagnostic/$SUITE/$1/$VARIANT/2019"; }
pk(){ echo "$ROUND/cache/$SUITE/lookback_$1/pack_$VARIANT.pt"; }

[[ -n "${PY_BIN:-}" ]] || { echo "[v0333] 必须设置 PY_BIN" >&2; exit 2; }
if [[ "$PY_BIN" = /* ]]; then PY="$PY_BIN"; else PY="$PWD/$PY_BIN"; fi
[[ -x "$PY" ]] || { echo "[v0333] PY_BIN 不可执行: $PY" >&2; exit 2; }
PROJECT_REAL=$(readlink -f "$PWD")
export PYTHONPATH="$PROJECT_REAL${PYTHONPATH:+:$PYTHONPATH}"
case "$PROJECT_REAL" in /lakebase/panyue/*) ;; *) echo "[v0333] 项目不在个人 Lakebase" >&2; exit 4;; esac

mkdir -p "$LOG" "$DQ_REPORT_ROOT"
for c in "${CANDIDATES[@]}"; do mkdir -p "$(dg "$c")" "$LOG/$c"; done
exec 9>"$ROUND/run_r4_2019_ablation_v0333.lock"
flock -n 9 || { echo "[v0333] 已有同口径 master 持锁" >&2; exit 3; }
printf '%s\n' "$$" > "$LOG/master.pid"

unset CUDA_VISIBLE_DEVICES
"$PY" -c 'import torch;n=torch.cuda.device_count();assert n==2,n;ns=[torch.cuda.get_device_name(i) for i in range(n)];assert all("H20" in x for x in ns),ns;print("[v0333] devices",ns)'
GPU_BUSY=$(nvidia-smi --query-compute-apps=pid,process_name --format=csv,noheader)
[[ -z "$GPU_BUSY" ]] || { echo "[v0333] GPU 已有计算进程，拒绝叠加:" >&2; printf '%s\n' "$GPU_BUSY" >&2; exit 4; }
{ date -Is; "$PY" -VV; nvidia-smi --query-gpu=index,name,uuid --format=csv,noheader
  sha256sum "$0" "$TRAINER" "$EXP/factor_r1.py" "$EXP/factor.py" "$REPORTER" \
    factor/panyue/us_abcm_research/SPEC.md; } > "$LOG/environment.txt"

echo "[v0333] 1/4 数据门"
"$PY" "$TRAINER" data-preflight --path daily --round r3 --ablation ab_wmse_p5 \
  --require-start 2006-01-04 --require-through 2019-12-31 2>&1 | tee "$LOG/data_preflight.log"
"$PY" "$DQ_VALIDATOR" --matrix-root .data/matrix --report-root "$DQ_REPORT_ROOT" \
  --required-through 2019-12-31 --expected-required-sessions 3522 2>&1 | tee "$LOG/full_matrix_dq.log"

echo "[v0333] 2/4 按 lookback 分组建 pack (单写者)"
for lb in $LB_NEEDED; do
  owner=${PACK_OWNER[$lb]}; P=$(pk "$lb")
  if [[ -f "$P" ]]; then
    "$PY" "$TRAINER" verify-pack --path daily --round r3 --ablation "$owner" \
      --output "$LOG/pack_verification_lb$lb.json"
  else
    echo "[v0333] build pack lookback=$lb owner=$owner"
    "$PY" "$TRAINER" build-pack --path daily --round r3 --ablation "$owner" \
      --require-start 2006-01-04 --require-through 2019-12-31 --knn-device cuda \
      2>&1 | tee "$LOG/build_pack_lb$lb.log"
    "$PY" "$TRAINER" verify-pack --path daily --round r3 --ablation "$owner" \
      --output "$LOG/pack_verification_lb$lb.json"
  fi
done

run_one(){
  local c=$1 gpu=$2
  export CUDA_VISIBLE_DEVICES="$gpu"
  echo "[$c] start on physical GPU$gpu (lookback=${LB[$c]})"
  "$PY" "$TRAINER" dag --path daily --round r3 --ablation "$c" \
    --years 2019 --seeds "$SEED" --max-parallel 1 --device cuda:0 2>&1 | tee "$LOG/$c/dag.log"
  "$PY" "$TRAINER" verify --path daily --round r3 --ablation "$c" \
    --years 2019 --seeds "$SEED" 2>&1 | tee "$LOG/$c/verify.log"
  "$PY" "$TRAINER" diagnostic-infer --path daily --round r3 --ablation "$c" \
    --year 2019 --seeds "$SEED" --device cuda:0 2>&1 | tee "$LOG/$c/diag.log"
  echo "[$c] done"
}

echo "[v0333] 3/4 两两并行训练"
FAIL=0
i=0
while [[ $i -lt ${#CANDIDATES[@]} ]]; do
  a=${CANDIDATES[$i]}; b=${CANDIDATES[$((i+1))]:-}
  run_one "$a" 0 > "$LOG/lane_$a.log" 2>&1 &
  p1=$!
  p2=""
  if [[ -n "$b" ]]; then run_one "$b" 1 > "$LOG/lane_$b.log" 2>&1 & p2=$!; fi
  wait "$p1" || { echo "[v0333] $a 失败" >&2; FAIL=1; }
  [[ -z "$p2" ]] || wait "$p2" || { echo "[v0333] $b 失败" >&2; FAIL=1; }
  echo "[v0333] 批次完成: $a $b"
  i=$((i+2))
done

echo "[v0333] 4/4 逐候选报告"
for c in "${CANDIDATES[@]}"; do
  K=$(ck "$c"); D=$(dg "$c"); lb=${LB[$c]}
  if [[ ! -s "$K/seed_$SEED.pt" ]]; then echo "[v0333] $c 无 checkpoint，跳过报告" >&2; FAIL=1; continue; fi
  "$PY" "$REPORTER" --epoch-metrics "$K/seed_$SEED.epoch_metrics.jsonl" \
    --checkpoint "$K/seed_$SEED.pt" --diagnostic-summary "$D/diagnostic_summary_seed_$SEED.json" \
    --group-root "$D/group_diagnostics" --pack-verification "$LOG/pack_verification_lb$lb.json" \
    --environment "$LOG/environment.txt" --seed "$SEED" \
    --output "$D/ablation_v0333_report.html" 2>&1 | tee "$LOG/$c/report.log" || FAIL=1
done
[[ ! -e "$ROUND/results/stage1_serving/$VARIANT/2019" ]] || { echo "[v0333] 禁止出现 2019 serving" >&2; exit 4; }
echo "[v0333] COMPLETE fail=$FAIL log=$LOG"
exit $FAIL
