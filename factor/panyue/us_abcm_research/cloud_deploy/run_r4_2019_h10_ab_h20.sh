#!/usr/bin/env bash
# US ABCM 0.3.32: short/long = 5/10 双标签窗 + 早停口径 A/B, on NVIDIA H20.
# Scope: daily / 2019 pre-roll / S1=990203 / baseline 16 alpha + 16 risk.
# 用法: 无参数。一次 master 跑完两个变体 —— 共享前置 (数据门/selftest/KNN/pack/smoke),
# 然后 h10_equal_r2 钉 GPU0、h10_logcap_r2 钉 GPU1 **并行**训练与推理。
# 两变体无 warm-start 依赖、checkpoint/diagnostic/log 根按 candidate 隔离, 唯一共享资源是
# pack (identity 不含 ablation), 故 pack 只在前置阶段由单写者建一次, 之后两 lane 只读复用。
# ★ 本轮不含数据污染修复与样本池筛选, 绝对数值仍受污染影响, 仅变体间对照有效。
set -euo pipefail

cd "$(dirname "$0")/../../../.."

EXP=factor/panyue/us_abcm_research/exploration
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
ROUND=factor/panyue/us_abcm_research/rounds/r3
TRAINER="$EXP/train_r1.py"
REPORTER="$EXP/render_common_cap_training_report.py"
DQ_VALIDATOR="$CLOUD/validate_required_matrices.py"
DEPLOY_SETTINGS="$CLOUD/settings.aliyuncs.yaml"
SUITE=h10_early_stop_ab_v0332
CANDIDATES=(h10_equal_r2 h10_logcap_r2)
PACK_OWNER=${CANDIDATES[0]}          # pack 单写者; 另一变体只读复用
declare -A CANDIDATE_GPU=([h10_equal_r2]=0 [h10_logcap_r2]=1)
VARIANT=us_abcm_daily_r3_ohlcv_ohlc4_ex_atri
SEED=990203
RUN_ID=${AQH_US_R3_H10_AB_RUN_ID:-$(date +%Y%m%dT%H%M%S)}
RUN_STATE_DIR=${AQH_US_R3_H10_AB_STATE_DIR:-$ROUND/logs/h10_ab_v0332_h20_$RUN_ID}
LOG="$RUN_STATE_DIR"
DQ_REPORT_ROOT="logs/dq_reports/us_abcm_r3_h10_ab_h20_$RUN_ID"
PACK="$ROUND/cache/$SUITE/lookback_30/pack_$VARIANT.pt"  # pack identity 不含 ablation, 两变体共享
ckpt_root()  { echo "$ROUND/checkpoints/stage1_diagnostic/$SUITE/$1/$VARIANT/2019"; }
diag_root()  { echo "$ROUND/results/stage1_diagnostic/$SUITE/$1/$VARIANT/2019"; }
report_html(){ echo "$(diag_root "$1")/h10_ab_training_report.html"; }

if [[ -z "${PY_BIN:-}" ]]; then
  echo "[h10-ab-v0332] 必须显式设置 PY_BIN=/lakebase/panyue/aqh/.venv/bin/python3" >&2
  exit 2
fi
if [[ "$PY_BIN" = /* ]]; then PY="$PY_BIN"; else PY="$PWD/$PY_BIN"; fi
[[ -x "$PY" ]] || { echo "[h10-ab-v0332] PY_BIN 不可执行: $PY" >&2; exit 2; }

PROJECT_REAL=$(readlink -f "$PWD" || true)
PY_PARENT=$(cd "$(dirname "$PY")" && pwd -P)
PY_PATH="$PY_PARENT/$(basename "$PY")"
case "$PROJECT_REAL" in /lakebase/panyue/*) ;; *) echo "[h10-ab-v0332] 项目不在个人 Lakebase: $PROJECT_REAL" >&2; exit 4;; esac
case "$PY_PATH" in "$PROJECT_REAL"/.venv/*) ;; *) echo "[h10-ab-v0332] Python 不在当前项目 .venv: $PY_PATH" >&2; exit 4;; esac

export AQH_COMPAT_DIR="$PWD/$CLOUD"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"
export AQH_US_ABCM_ALLOW_TRAINING=1
export CUDA_DEVICE_ORDER=PCI_BUS_ID

for command_name in cmp flock nvidia-smi readlink sha256sum; do
  command -v "$command_name" >/dev/null || { echo "[h10-ab-v0332] 缺命令: $command_name" >&2; exit 2; }
done
mkdir -p "$ROUND" "$LOG" "$DQ_REPORT_ROOT"
for candidate in "${CANDIDATES[@]}"; do mkdir -p "$(diag_root "$candidate")"; done
exec 9>"$ROUND/run_r4_2019_h10_ab_h20.lock"
flock -n 9 || { echo "[h10-ab-v0332] 已有同口径 H20 master 持锁" >&2; exit 3; }

printf '%s\n' "$$" > "$RUN_STATE_DIR/master.pid.tmp"
mv "$RUN_STATE_DIR/master.pid.tmp" "$RUN_STATE_DIR/master.pid"
printf '255\n' > "$RUN_STATE_DIR/master.exitcode.tmp"
mv "$RUN_STATE_DIR/master.exitcode.tmp" "$RUN_STATE_DIR/master.exitcode"
on_exit() {
  local rc=$?
  trap - EXIT INT TERM
  printf '%s\n' "$rc" > "$RUN_STATE_DIR/master.exitcode.tmp"
  mv "$RUN_STATE_DIR/master.exitcode.tmp" "$RUN_STATE_DIR/master.exitcode"
  exit "$rc"
}
trap 'exit 130' INT TERM
trap on_exit EXIT

echo "[h10-ab-v0332] run_id=$RUN_ID python=$PY state=$RUN_STATE_DIR"
if [[ ! -f config/settings.yaml ]] || ! cmp -s "$DEPLOY_SETTINGS" config/settings.yaml; then
  echo "[h10-ab-v0332] config/settings.yaml 必须与 H20 部署配置一致" >&2
  exit 4
fi

EXPECTED_DATA_ROOT=${AQH_EXPECTED_DATA_ROOT:-/lakebase/panyue/aqh-data}
[[ -L .data ]] || { echo "[h10-ab-v0332] .data 必须是 Lakebase overlay 软链接" >&2; exit 4; }
DATA_LINK=$(readlink .data || true)
[[ "$DATA_LINK" == "../aqh-data" ]] || { echo "[h10-ab-v0332] .data 必须指向 ../aqh-data，实际=$DATA_LINK" >&2; exit 4; }
DATA_REAL=$(readlink -f .data || true)
EXPECTED_DATA_ROOT=$(readlink -f "$EXPECTED_DATA_ROOT" || true)
[[ -n "$DATA_REAL" && "$DATA_REAL" == "$EXPECTED_DATA_ROOT" ]] || {
  echo "[h10-ab-v0332] .data 指向错误: actual=$DATA_REAL expected=$EXPECTED_DATA_ROOT" >&2
  exit 4
}
case "$DATA_REAL" in /lakebase/panyue/*) ;; *) echo "[h10-ab-v0332] .data 不在个人 Lakebase: $DATA_REAL" >&2; exit 4;; esac
[[ -d .data/matrix ]] || { echo "[h10-ab-v0332] matrix 目录不存在" >&2; exit 4; }

"$PY" -c 'import datetime, os, pathlib, sitecustomize, sys; project=pathlib.Path.cwd().resolve(); assert pathlib.Path(sys.prefix).resolve() == (project/".venv").resolve(); expected=(pathlib.Path(os.environ["AQH_COMPAT_DIR"])/"sitecustomize.py").resolve(); assert pathlib.Path(sitecustomize.__file__).resolve() == expected; assert datetime.UTC is datetime.timezone.utc; import numpy,pandas,pyarrow,sqlalchemy,torch,yaml; assert sys.version_info[:2] == (3,10); assert numpy.__version__ == "1.26.4"; assert pandas.__version__ == "2.2.3"; assert pyarrow.__version__ == "18.1.0"; assert sqlalchemy.__version__ == "2.0.49"; assert torch.__version__ == "2.3.0.3.post1+cu121"; assert torch.version.cuda == "12.1"; print("[h10-ab-v0332] runtime packages PASS",sys.version.split()[0],torch.__version__)'

mapfile -t GPU_INFO < <(nvidia-smi --query-gpu=index,name,uuid,memory.total --format=csv,noheader)
[[ "${#GPU_INFO[@]}" -eq 2 ]] || { echo "[h10-ab-v0332] 要求恰好 2 张 GPU，实际=${#GPU_INFO[@]}" >&2; exit 4; }
for line in "${GPU_INFO[@]}"; do
  [[ "$line" == *"H20"* ]] || { echo "[h10-ab-v0332] 非 H20: $line" >&2; exit 4; }
done
GPU_COMPUTE=$(nvidia-smi --query-compute-apps=pid,process_name,used_gpu_memory --format=csv,noheader,nounits)
[[ -z "$GPU_COMPUTE" ]] || { echo "[h10-ab-v0332] GPU 已有计算进程，拒绝叠加:" >&2; printf '%s\n' "$GPU_COMPUTE" >&2; exit 4; }

"$PY" - <<'PY'
import torch
assert torch.cuda.is_available(), "CUDA unavailable"
assert torch.cuda.device_count() == 2, torch.cuda.device_count()
for index in range(2):
    name = torch.cuda.get_device_name(index)
    assert "H20" in name, (index, name)
    assert torch.cuda.get_device_capability(index) >= (9, 0)
    value = (torch.ones(32, 32, device=index) @ torch.ones(32, 32, device=index)).sum()
    assert float(value.cpu()) == 32768.0
print("[h10-ab-v0332] two-card CUDA smoke PASS")
PY

# 0.3.32 A/B: 两变体各独占一张 H20, 因此顶层保持两卡可见,
# 由 run_lane 内部按 CANDIDATE_GPU 各自 pin。smoke (4/6) 在 lane 之前串行跑, 用 cuda:0。
unset CUDA_VISIBLE_DEVICES
"$PY" -c 'import torch; n=torch.cuda.device_count(); assert n==2, n; names=[torch.cuda.get_device_name(i) for i in range(n)]; assert all("H20" in x for x in names), names; print("[h10-ab-v0332] training devices",names)'
for candidate in "${CANDIDATES[@]}"; do
  gpu=${CANDIDATE_GPU[$candidate]}
  [[ "$gpu" == "0" || "$gpu" == "1" ]] || { echo "[h10-ab-v0332] $candidate GPU 绑定非法: $gpu" >&2; exit 4; }
  echo "[h10-ab-v0332] lane 绑定 $candidate -> 物理 GPU$gpu"
done

MOUNT_RESTARTS_BEFORE=unavailable
if command -v systemctl >/dev/null && systemctl show lakebase-mount.service >/dev/null 2>&1; then
  MOUNT_RESTARTS_BEFORE=$(systemctl show lakebase-mount.service -p NRestarts --value)
fi
{
  date -Is
  "$PY" -VV
  "$PY" -c 'import numpy,pandas,pyarrow,torch; print("numpy",numpy.__version__); print("pandas",pandas.__version__); print("pyarrow",pyarrow.__version__); print("torch",torch.__version__,torch.version.cuda); print("visible_devices",[torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])'
  nvidia-smi --query-gpu=index,name,uuid,driver_version,memory.total --format=csv,noheader
  sha256sum "$0" "$TRAINER" "$EXP/factor_r1.py" "$EXP/factor.py" "$REPORTER" "$DQ_VALIDATOR" factor/panyue/us_abcm_research/SPEC.md
} > "$LOG/environment.txt.tmp"
mv "$LOG/environment.txt.tmp" "$LOG/environment.txt"

echo "[h10-ab-v0332] 1/6 data gates: five OHLCV + repaired cap + current identity"
"$PY" "$TRAINER" data-preflight --path daily --round r3 --ablation "$PACK_OWNER" \
  --require-start 2006-01-04 --require-through 2019-12-31 2>&1 | tee "$LOG/data_preflight.log"
"$PY" "$DQ_VALIDATOR" --matrix-root .data/matrix --report-root "$DQ_REPORT_ROOT" \
  --required-through 2019-12-31 --expected-required-sessions 3522 2>&1 | tee "$LOG/full_matrix_dq.log"

echo "[h10-ab-v0332] 2/6 selftest and actual-data KNN CPU/CUDA parity"
for candidate in "${CANDIDATES[@]}"; do
  "$PY" "$TRAINER" selftest --path daily --round r3 --ablation "$candidate" \
    2>&1 | tee "$LOG/selftest_$candidate.log"
done
"$PY" "$TRAINER" knn-parity --path daily --round r3 --ablation "$PACK_OWNER" \
  --require-start 2006-01-04 --require-through 2019-12-31 \
  --end 2018-12-31 --days 520 --max-symbols 300 2>&1 | tee "$LOG/knn_parity.log"

echo "[h10-ab-v0332] 3/6 shared pack build/verification (single writer=$PACK_OWNER)"
# pack identity 不含 ablation, 两变体共用同一份; 只允许 PACK_OWNER 写, 避免并行写竞争。
if [[ -f "$PACK" ]]; then
  "$PY" "$TRAINER" verify-pack --path daily --round r3 --ablation "$PACK_OWNER" \
    --output "$LOG/pack_verification.json"
else
  "$PY" "$TRAINER" build-pack --path daily --round r3 --ablation "$PACK_OWNER" \
    --require-start 2006-01-04 --require-through 2019-12-31 --knn-device cuda \
    2>&1 | tee "$LOG/build_pack.log"
  "$PY" "$TRAINER" verify-pack --path daily --round r3 --ablation "$PACK_OWNER" \
    --output "$LOG/pack_verification.json"
fi
# 另一变体对同一 pack 做只读校验, 确认两 lane 消费的是同一份事实。
for candidate in "${CANDIDATES[@]}"; do
  [[ "$candidate" == "$PACK_OWNER" ]] && continue
  "$PY" "$TRAINER" verify-pack --path daily --round r3 --ablation "$candidate" \
    --output "$LOG/pack_verification_$candidate.json"
done

echo "[h10-ab-v0332] 4/6 actual-data P14 smoke (GPU0, 串行, 不与训练重叠)"
"$PY" "$TRAINER" smoke --path daily --round r3 --ablation "$PACK_OWNER" \
  --year 2019 --max-symbols 300 --max-epochs 2 --max-train-days 60 --device cuda:0 \
  2>&1 | tee "$LOG/smoke.log"

echo "[h10-ab-v0332] 5/6 两变体并行训练: 每变体独占一张 H20"
# 无 warm-start 依赖, checkpoint/diagnostic 根按 candidate 隔离, 故可并行。
# CUDA_VISIBLE_DEVICES 把物理卡重映射为 cuda:0, 与既有 ablation launcher 同一模式。
run_lane() {
  local candidate=$1
  local gpu_id=${CANDIDATE_GPU[$candidate]}
  local lane_log="$LOG/$candidate"
  mkdir -p "$lane_log"
  export CUDA_VISIBLE_DEVICES="$gpu_id"
  echo "[$candidate] 训练开始, 物理 GPU$gpu_id"
  "$PY" "$TRAINER" dag --path daily --round r3 --ablation "$candidate" \
    --years 2019 --seeds "$SEED" --max-parallel 1 --device cuda:0 \
    2>&1 | tee "$lane_log/dag.log"
  "$PY" "$TRAINER" verify --path daily --round r3 --ablation "$candidate" \
    --years 2019 --seeds "$SEED" 2>&1 | tee "$lane_log/verify.log"
  "$PY" "$TRAINER" diagnostic-infer --path daily --round r3 --ablation "$candidate" \
    --year 2019 --seeds "$SEED" --device cuda:0 2>&1 | tee "$lane_log/diagnostic_infer.log"
  echo "[$candidate] 训练+推理完成, 物理 GPU$gpu_id"
}
LANE_PIDS=()
for candidate in "${CANDIDATES[@]}"; do
  run_lane "$candidate" > "$LOG/lane_$candidate.log" 2>&1 &
  LANE_PIDS+=("$!")
done
LANE_FAIL=0
for pid in "${LANE_PIDS[@]}"; do
  wait "$pid" || LANE_FAIL=1
done
[[ "$LANE_FAIL" -eq 0 ]] || { echo "[h10-ab-v0332] 至少一个 lane 失败, 见 lane_*.log" >&2; exit 5; }

echo "[h10-ab-v0332] 6/6 逐变体产物验收 + HTML 报告 + research-only 边界"
for candidate in "${CANDIDATES[@]}"; do
  ckpt="$(ckpt_root "$candidate")/seed_$SEED.pt"
  epochs="$(ckpt_root "$candidate")/seed_$SEED.epoch_metrics.jsonl"
  diag="$(diag_root "$candidate")/diagnostic_summary_seed_$SEED.json"
  groups="$(diag_root "$candidate")/group_diagnostics"
  html="$(report_html "$candidate")"
  [[ -s "$ckpt" && -s "$epochs" && -s "$diag" && -s "$groups/summary.json" ]] \
    || { echo "[h10-ab-v0332] $candidate 训练/推理/分组产物缺失" >&2; exit 4; }
  for mode in hold_short hold_long; do
    for artifact in group_nav group_returns long_short_nav long_short_returns turnover period_audit membership; do
      [[ -s "$groups/$mode/$artifact.parquet" ]] \
        || { echo "[h10-ab-v0332] $candidate 分组产物缺失: $mode/$artifact" >&2; exit 4; }
    done
  done
  "$PY" "$REPORTER" --epoch-metrics "$epochs" --checkpoint "$ckpt" \
    --diagnostic-summary "$diag" --group-root "$groups" \
    --pack-verification "$LOG/pack_verification.json" \
    --environment "$LOG/environment.txt" --seed "$SEED" --output "$html" \
    2>&1 | tee "$LOG/report_$candidate.log"
  [[ -s "$html" && -s "${html%.html}.json" ]] \
    || { echo "[h10-ab-v0332] $candidate HTML/JSON 报告缺失" >&2; exit 4; }
done
[[ ! -e "$ROUND/results/stage1_serving/$VARIANT/2019" ]] || { echo "[h10-ab-v0332] 禁止出现 2019 serving" >&2; exit 4; }

MOUNT_RESTARTS_AFTER=$MOUNT_RESTARTS_BEFORE
if [[ "$MOUNT_RESTARTS_BEFORE" != unavailable ]]; then
  MOUNT_RESTARTS_AFTER=$(systemctl show lakebase-mount.service -p NRestarts --value)
  [[ "$MOUNT_RESTARTS_AFTER" == "$MOUNT_RESTARTS_BEFORE" ]] || { echo "[h10-ab-v0332] Lakebase 重启计数增长: $MOUNT_RESTARTS_BEFORE->$MOUNT_RESTARTS_AFTER" >&2; exit 4; }
fi
: > "$LOG/report_path.txt.tmp"
for candidate in "${CANDIDATES[@]}"; do
  printf '%s\t%s\n' "$candidate" "$(report_html "$candidate")" >> "$LOG/report_path.txt.tmp"
done
mv "$LOG/report_path.txt.tmp" "$LOG/report_path.txt"
echo "[h10-ab-v0332] COMPLETE 两变体并行完成 mount_restarts=$MOUNT_RESTARTS_BEFORE->$MOUNT_RESTARTS_AFTER"
cat "$LOG/report_path.txt"
