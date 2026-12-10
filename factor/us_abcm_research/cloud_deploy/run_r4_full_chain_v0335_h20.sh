#!/usr/bin/env bash
# US ABCM 0.3.35 完整训练链: 5 seed × 2019 冷启动 + 2020-2026 热启动。
# 数据合约已迁移到自建清洗链 (四价/成交量/身份轴/市值全部 clean 版);
# 市值加权彻底退出 —— 早停 R² 与分组净值一律等权。
#
# GPU 编排: 双 H20, 每卡两个 seed 并行 (lane 内 --max-parallel 2, lane 间独占物理卡)。
#   lane0 -> GPU0: seeds 990203, 3407, 42   (3 条链, 同时最多 2 条)
#   lane1 -> GPU1: seeds 1729, 1447         (2 条链)
# 为什么不用 --gpu-ids: dag 内置"每卡同时最多一条链"约束 (max_parallel <= len(gpu_ids)),
# 显式 lane + CUDA_VISIBLE_DEVICES 才能做到每卡两条。
set -euo pipefail
cd "$(dirname "$0")/../../../.."

EXP=factor/panyue/us_abcm_research/exploration
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
ROUND=factor/panyue/us_abcm_research/rounds/r3
TRAINER="$EXP/train_r1.py"
REPORTER="$EXP/render_common_cap_training_report.py"
DQ_VALIDATOR="$CLOUD/validate_required_matrices.py"
VARIANT=us_abcm_daily_r3_ohlcv_ohlc4_ex_atri
YEARS=2019-2026
LANE0_SEEDS="990203,3407,42"
LANE1_SEEDS="1729,1447"
ALL_SEEDS="990203,3407,1729,1447,42"
RUN_ID=${AQH_V0335_RUN_ID:-$(date +%Y%m%dT%H%M%S)}
LOG=$ROUND/logs/full_chain_v0335_h20_$RUN_ID
DQ_REPORT_ROOT="logs/dq_reports/us_abcm_v0335_$RUN_ID"

[[ -n "${PY_BIN:-}" ]] || { echo "[v0335] 必须设置 PY_BIN" >&2; exit 2; }
if [[ "$PY_BIN" = /* ]]; then PY="$PY_BIN"; else PY="$PWD/$PY_BIN"; fi
[[ -x "$PY" ]] || { echo "[v0335] PY_BIN 不可执行: $PY" >&2; exit 2; }
PROJECT_REAL=$(readlink -f "$PWD")
export PYTHONPATH="$PROJECT_REAL${PYTHONPATH:+:$PYTHONPATH}"
case "$PROJECT_REAL" in /lakebase/panyue/*) ;; *) echo "[v0335] 项目不在个人 Lakebase" >&2; exit 4;; esac

mkdir -p "$LOG" "$DQ_REPORT_ROOT" "$LOG/lane0" "$LOG/lane1"
exec 9>"$ROUND/run_r4_full_chain_v0335.lock"
flock -n 9 || { echo "[v0335] 已有同口径 master 持锁" >&2; exit 3; }
printf '%s\n' "$$" > "$LOG/master.pid"

unset CUDA_VISIBLE_DEVICES
"$PY" -c 'import torch;n=torch.cuda.device_count();assert n==2,n;ns=[torch.cuda.get_device_name(i) for i in range(n)];assert all("H20" in x for x in ns),ns;print("[v0335] devices",ns)'
GPU_BUSY=$(nvidia-smi --query-compute-apps=pid,process_name --format=csv,noheader)
[[ -z "$GPU_BUSY" ]] || { echo "[v0335] GPU 已有计算进程，拒绝叠加:" >&2; printf '%s\n' "$GPU_BUSY" >&2; exit 4; }
{ date -Is; "$PY" -VV; nvidia-smi --query-gpu=index,name,uuid --format=csv,noheader
  sha256sum "$0" "$TRAINER" "$EXP/factor_r1.py" "$EXP/factor.py" "$REPORTER" \
    factor/panyue/us_abcm_research/SPEC.md; } > "$LOG/environment.txt"

echo "[v0335] 1/5 数据门"
"$PY" "$TRAINER" data-preflight --path daily --round r3 \
  --require-start 2006-01-04 --require-through 2026-08-25 2>&1 | tee "$LOG/data_preflight.log"
# 正式训练门 = 不传 --required-through: 默认即 2026-08-25 / 5192 sessions (mode=formal)。
# 传了反而 fail-closed —— 该参数只接受 SPEC 0.3.17 冻结的 2019 诊断截止日, 且必须与
# --expected-required-sessions 同时给, 否则 _resolve_gate_contract 直接 ValueError。
"$PY" "$DQ_VALIDATOR" --matrix-root .data/matrix --report-root "$DQ_REPORT_ROOT" \
  2>&1 | tee "$LOG/full_matrix_dq.log"

echo "[v0335] 2/5 KNN parity"
"$PY" "$TRAINER" knn-parity --path daily --round r3 2>&1 | tee "$LOG/knn_parity.log"

echo "[v0335] 3/5 建 pack (单写者)"
"$PY" "$TRAINER" build-pack --path daily --round r3 \
  --require-start 2006-01-04 --require-through 2026-08-25 --knn-device cuda \
  2>&1 | tee "$LOG/build_pack.log"
"$PY" "$TRAINER" verify-pack --path daily --round r3 \
  --output "$LOG/pack_verification.json" 2>&1 | tee "$LOG/verify_pack.log"

run_lane(){
  local lane=$1 gpu=$2 seeds=$3
  export CUDA_VISIBLE_DEVICES="$gpu"
  echo "[$lane] start on physical GPU$gpu seeds=$seeds years=$YEARS"
  "$PY" "$TRAINER" dag --path daily --round r3 \
    --years "$YEARS" --seeds "$seeds" --max-parallel 2 --device cuda:0 \
    2>&1 | tee "$LOG/$lane/dag.log"
  echo "[$lane] done"
}

echo "[v0335] 4/5 双卡训练 (每卡两 seed 并行)"
FAIL=0
run_lane lane0 0 "$LANE0_SEEDS" > "$LOG/lane0.log" 2>&1 & p0=$!
run_lane lane1 1 "$LANE1_SEEDS" > "$LOG/lane1.log" 2>&1 & p1=$!
wait "$p0" || { echo "[v0335] lane0 失败" >&2; FAIL=1; }
wait "$p1" || { echo "[v0335] lane1 失败" >&2; FAIL=1; }

echo "[v0335] 5/5 校验 + 2019 诊断推理"
unset CUDA_VISIBLE_DEVICES
"$PY" "$TRAINER" verify --path daily --round r3 --years "$YEARS" --seeds "$ALL_SEEDS" \
  2>&1 | tee "$LOG/verify.log" || FAIL=1
"$PY" "$TRAINER" diagnostic-infer --path daily --round r3 \
  --year 2019 --seeds "$ALL_SEEDS" --device cuda:0 2>&1 | tee "$LOG/diag_2019.log" || FAIL=1

echo "[v0335] COMPLETE fail=$FAIL log=$LOG"
exit $FAIL
