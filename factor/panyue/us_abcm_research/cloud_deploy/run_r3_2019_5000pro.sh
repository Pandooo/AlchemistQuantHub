#!/usr/bin/env bash
# US ABCM 0.3.15: daily/weekly 2019-only diagnostic training on 2x RTX PRO 5000.
set -euo pipefail

cd "$(dirname "$0")/../../../.."

EXP=factor/panyue/us_abcm_research/exploration
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
ROUND=factor/panyue/us_abcm_research/rounds/r3
TRAINER="$EXP/train_r1.py"
DQ_VALIDATOR="$CLOUD/validate_required_matrices.py"
RUN_ID=${AQH_US_R3_2019_RUN_ID:-$(date +%Y%m%dT%H%M%S)}
RUN_STATE_DIR=${AQH_US_R3_2019_RUN_STATE_DIR:-$ROUND/logs/test_2019_5000pro_$RUN_ID}
LOG="$RUN_STATE_DIR"
DQ_REPORT_ROOT="logs/dq_reports/us_abcm_r3_2019_5000pro_$RUN_ID"

if [[ -z "${PY_BIN:-}" ]]; then
  echo "[us-r3-2019] 必须显式设置 PY_BIN 为 5000 Pro 专用 Python" >&2
  exit 2
fi
if [[ "$PY_BIN" = /* ]]; then
  PY="$PY_BIN"
else
  PY="$PWD/$PY_BIN"
fi
[[ -x "$PY" ]] || { echo "[us-r3-2019] PY_BIN 不可执行: $PY" >&2; exit 2; }

PROJECT_REAL=$(readlink -f "$PWD" || true)
case "$PROJECT_REAL" in
  /lakebase/panyue/*) ;;
  *) echo "[us-r3-2019] 项目必须位于个人 Lakebase: $PROJECT_REAL" >&2; exit 4 ;;
esac

for command_name in flock nvidia-smi readlink sha256sum; do
  command -v "$command_name" >/dev/null || {
    echo "[us-r3-2019] 缺少运行命令: $command_name" >&2
    exit 2
  }
done

mkdir -p "$ROUND" "$LOG" "$DQ_REPORT_ROOT"
exec 9>"$ROUND/run_r3_2019_5000pro.lock"
flock -n 9 || {
  echo "[us-r3-2019] 已有 2019 测试 master 持锁，拒绝重复启动" >&2
  exit 3
}

printf '%s\n' "$$" > "$RUN_STATE_DIR/master.pid.tmp"
mv "$RUN_STATE_DIR/master.pid.tmp" "$RUN_STATE_DIR/master.pid"
printf '255\n' > "$RUN_STATE_DIR/master.exitcode.tmp"
mv "$RUN_STATE_DIR/master.exitcode.tmp" "$RUN_STATE_DIR/master.exitcode"

declare -a CHILD_PIDS=()
terminate_children() {
  local pid
  set +e
  for pid in "${CHILD_PIDS[@]}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill -TERM "$pid" 2>/dev/null
    fi
  done
  for pid in "${CHILD_PIDS[@]}"; do
    wait "$pid" 2>/dev/null
  done
  set -e
}
on_exit() {
  local rc=$?
  trap - EXIT INT TERM
  terminate_children
  printf '%s\n' "$rc" > "$RUN_STATE_DIR/master.exitcode.tmp"
  mv "$RUN_STATE_DIR/master.exitcode.tmp" "$RUN_STATE_DIR/master.exitcode"
  exit "$rc"
}
trap 'exit 130' INT TERM
trap on_exit EXIT

echo "[us-r3-2019] run_id=$RUN_ID python=$PY state=$RUN_STATE_DIR"

if [[ ! -L .data ]]; then
  echo "[us-r3-2019] .data 必须是个人 Lakebase overlay 软链接" >&2
  exit 4
fi
DATA_REAL=$(readlink -f .data || true)
case "$DATA_REAL" in
  /lakebase/panyue/*) ;;
  *) echo "[us-r3-2019] .data 不在个人 Lakebase: $DATA_REAL" >&2; exit 4 ;;
esac
[[ -d .data/matrix ]] || { echo "[us-r3-2019] matrix 目录不存在" >&2; exit 4; }
echo "[us-r3-2019] Lakebase data root verified: $DATA_REAL"

mapfile -t GPU_INFO < <(nvidia-smi \
  --query-gpu=index,name,uuid,memory.total \
  --format=csv,noheader)
if [[ "${#GPU_INFO[@]}" -ne 2 ]]; then
  echo "[us-r3-2019] 要求恰好 2 张 GPU，实际=${#GPU_INFO[@]}" >&2
  printf '%s\n' "${GPU_INFO[@]}" >&2
  exit 4
fi
for line in "${GPU_INFO[@]}"; do
  if [[ "$line" != *"RTX PRO 5000"* ]]; then
    echo "[us-r3-2019] GPU 型号不是 RTX PRO 5000: $line" >&2
    exit 4
  fi
done
printf '[us-r3-2019] GPU %s\n' "${GPU_INFO[@]}"

GPU_COMPUTE=$(nvidia-smi \
  --query-compute-apps=pid,process_name,used_gpu_memory \
  --format=csv,noheader,nounits)
if [[ -n "$GPU_COMPUTE" ]]; then
  echo "[us-r3-2019] GPU 已有 compute 进程，拒绝叠加:" >&2
  printf '%s\n' "$GPU_COMPUTE" >&2
  exit 4
fi
echo "[us-r3-2019] GPU idle gate PASS"

"$PY" - <<'PY'
import torch
assert torch.cuda.is_available(), "CUDA unavailable"
assert torch.cuda.device_count() == 2, torch.cuda.device_count()
for index in range(2):
    name = torch.cuda.get_device_name(index)
    capability = torch.cuda.get_device_capability(index)
    assert "RTX PRO 5000" in name, (index, name)
    assert capability >= (12, 0), (index, capability)
    with torch.cuda.device(index):
        value = (torch.ones(32, 32, device=index) @ torch.ones(32, 32, device=index)).sum()
        assert float(value.cpu()) == 32768.0
print("[us-r3-2019] torch CUDA smoke PASS", torch.__version__, torch.version.cuda)
PY

MOUNT_RESTARTS_BEFORE=unavailable
if command -v systemctl >/dev/null && systemctl show lakebase-mount.service >/dev/null 2>&1; then
  MOUNT_RESTARTS_BEFORE=$(systemctl show lakebase-mount.service -p NRestarts --value)
fi
echo "[us-r3-2019] lakebase NRestarts before=$MOUNT_RESTARTS_BEFORE"

{
  date -Is
  "$PY" -VV
  "$PY" -c 'import numpy, pandas, pyarrow, torch; print("numpy", numpy.__version__); print("pandas", pandas.__version__); print("pyarrow", pyarrow.__version__); print("torch", torch.__version__, "cuda", torch.version.cuda); print("devices", [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])'
  nvidia-smi --query-gpu=index,name,uuid,driver_version,memory.total --format=csv,noheader
  sha256sum "$0" "$TRAINER" "$EXP/factor_r1.py" "$EXP/factor.py" "$DQ_VALIDATOR" factor/panyue/us_abcm_research/SPEC.md
} > "$LOG/environment.txt.tmp"
mv "$LOG/environment.txt.tmp" "$LOG/environment.txt"

echo "[us-r3-2019] 1/5 five-matrix metadata/footer preflight"
"$PY" "$TRAINER" data-preflight --path daily --round r3 \
  2>&1 | tee "$LOG/data_preflight.log"

echo "[us-r3-2019] 2/5 full matrix DQ after ATRI research exclusion"
"$PY" "$DQ_VALIDATOR" \
  --matrix-root .data/matrix \
  --report-root "$DQ_REPORT_ROOT" \
  2>&1 | tee "$LOG/full_matrix_dq.log"

variant_for_path() {
  case "$1" in
    daily) printf '%s\n' us_abcm_daily_r3_ohlcv_ohlc4_ex_atri ;;
    weekly) printf '%s\n' us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri ;;
    *) return 2 ;;
  esac
}

prepare_path() {
  local path_name=$1
  local gpu_id=$2
  cd "$PROJECT_REAL"
  local variant
  local path_log
  local pack
  variant=$(variant_for_path "$path_name")
  path_log="$LOG/$path_name"
  pack="$ROUND/cache/pack_${variant}.pt"
  mkdir -p "$path_log"
  export CUDA_DEVICE_ORDER=PCI_BUS_ID
  export CUDA_VISIBLE_DEVICES="$gpu_id"

  echo "[$path_name] deterministic selftest"
  "$PY" "$TRAINER" selftest --path "$path_name" --round r3

  echo "[$path_name] actual-data CPU/CUDA KNN parity"
  "$PY" "$TRAINER" knn-parity --path "$path_name" --round r3 \
    --end 2018-12-31 --days 520 --max-symbols 300

  if [[ -f "$pack" ]]; then
    echo "[$path_name] pack 已存在，只允许当前 identity 验证通过后复用: $pack"
    "$PY" "$TRAINER" verify-pack --path "$path_name" --round r3 \
      --output "$path_log/pack_verification.json"
  else
    echo "[$path_name] build fresh schema-4 pack"
    "$PY" "$TRAINER" build-pack --path "$path_name" --round r3 \
      --knn-device cuda
    "$PY" "$TRAINER" verify-pack --path "$path_name" --round r3 \
      --output "$path_log/pack_verification.json"
  fi

  echo "[$path_name] P14 actual-data smoke on GPU$gpu_id"
  "$PY" "$TRAINER" smoke --path "$path_name" --round r3 --year 2019 \
    --max-symbols 300 --max-epochs 2 --max-train-days 60 --device cuda:0
}

run_parallel_stage() {
  local stage_name=$1
  shift
  local rc=0
  local child_rc
  CHILD_PIDS=()
  for command_text in "$@"; do
    bash -lc "$command_text" &
    CHILD_PIDS+=("$!")
  done
  set +e
  for pid in "${CHILD_PIDS[@]}"; do
    wait "$pid"
    child_rc=$?
    if [[ "$child_rc" -ne 0 ]]; then
      rc=$child_rc
    fi
  done
  set -e
  CHILD_PIDS=()
  if [[ "$rc" -ne 0 ]]; then
    echo "[us-r3-2019] parallel stage failed: $stage_name rc=$rc" >&2
    return "$rc"
  fi
}

export -f variant_for_path prepare_path
export PY TRAINER ROUND LOG PROJECT_REAL

echo "[us-r3-2019] 3/5 build/verify/smoke daily and weekly, one path per GPU"
mkdir -p "$LOG/daily" "$LOG/weekly"
run_parallel_stage prepare \
  'prepare_path daily 0 >"$LOG/daily/prepare.log" 2>&1' \
  'prepare_path weekly 1 >"$LOG/weekly/prepare.log" 2>&1'

echo "[us-r3-2019] prepare daily tail"
tail -n 30 "$LOG/daily/prepare.log"
echo "[us-r3-2019] prepare weekly tail"
tail -n 30 "$LOG/weekly/prepare.log"

train_and_diagnose_path() {
  local path_name=$1
  local gpu_id=$2
  local path_log="$LOG/$path_name"
  export CUDA_DEVICE_ORDER=PCI_BUS_ID
  export CUDA_VISIBLE_DEVICES="$gpu_id"
  export AQH_US_ABCM_ALLOW_TRAINING=1

  echo "[$path_name] full 2019-only five-seed training on GPU$gpu_id"
  "$PY" "$TRAINER" dag --path "$path_name" --round r3 \
    --years 2019 --max-parallel 1 --device cuda:0
  "$PY" "$TRAINER" verify --path "$path_name" --round r3 --years 2019

  echo "[$path_name] 2019 research diagnostic inference"
  "$PY" "$TRAINER" diagnostic-infer --path "$path_name" --round r3 \
    --year 2019 --device cuda:0
  cp "$ROUND/results/stage1_diagnostic/$(variant_for_path "$path_name")/2019/diagnostic_summary.json" \
    "$path_log/diagnostic_summary.json"
}
export -f train_and_diagnose_path
export AQH_US_ABCM_ALLOW_TRAINING=1

echo "[us-r3-2019] 4/5 daily and weekly full 2019 training + immediate inference"
run_parallel_stage train_and_diagnose \
  'train_and_diagnose_path daily 0 >"$LOG/daily/train_and_diagnose.log" 2>&1' \
  'train_and_diagnose_path weekly 1 >"$LOG/weekly/train_and_diagnose.log" 2>&1'

echo "[us-r3-2019] 5/5 verify strict boundary and summarize"
for path_name in daily weekly; do
  variant=$(variant_for_path "$path_name")
  [[ ! -e "$ROUND/results/stage1_serving/$variant/2019" ]] || {
    echo "[$path_name] 禁止出现 2019 serving" >&2
    exit 4
  }
  [[ -s "$ROUND/results/stage1_diagnostic/$variant/2019/diagnostic_summary.json" ]] || {
    echo "[$path_name] diagnostic summary 缺失" >&2
    exit 4
  }
done

if [[ "$MOUNT_RESTARTS_BEFORE" != unavailable ]]; then
  MOUNT_RESTARTS_AFTER=$(systemctl show lakebase-mount.service -p NRestarts --value)
  [[ "$MOUNT_RESTARTS_AFTER" == "$MOUNT_RESTARTS_BEFORE" ]] || {
    echo "[us-r3-2019] Lakebase mount restart drift: $MOUNT_RESTARTS_BEFORE -> $MOUNT_RESTARTS_AFTER" >&2
    exit 4
  }
fi

"$PY" - "$ROUND" <<'PY'
from pathlib import Path
import json
import sys
root = Path(sys.argv[1]) / "results" / "stage1_diagnostic"
for path_name, variant in (
    ("daily", "us_abcm_daily_r3_ohlcv_ohlc4_ex_atri"),
    ("weekly", "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"),
):
    payload = json.loads((root / variant / "2019" / "diagnostic_summary.json").read_text(encoding="utf-8"))
    print(path_name, "ensemble_ic20", payload["ensemble"]["ic20"])
PY

echo "[us-r3-2019] ALL PASS — 2019 diagnostic complete; 2020 not started"
