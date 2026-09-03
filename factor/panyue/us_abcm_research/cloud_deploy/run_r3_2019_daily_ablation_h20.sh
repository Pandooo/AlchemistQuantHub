#!/usr/bin/env bash
# US ABCM 0.3.26: 9 new daily/2019/S1 OFAT candidates vs frozen v0.3.21 16/16.
# Hardware contract: 2x NVIDIA H20, exactly 2 training processes per card.
set -euo pipefail

cd "$(dirname "$0")/../../../.."

EXP=factor/panyue/us_abcm_research/exploration
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
ROUND=factor/panyue/us_abcm_research/rounds/r3
TRAINER="$EXP/train_r1.py"
DQ_VALIDATOR="$CLOUD/validate_required_matrices.py"
DEPLOY_SETTINGS="$CLOUD/settings.aliyuncs.yaml"
RUN_ID=${AQH_US_R3_DAILY_ABLATION_RUN_ID:-$(date +%Y%m%dT%H%M%S)}
RUN_STATE_DIR=${AQH_US_R3_DAILY_ABLATION_STATE_DIR:-$ROUND/logs/daily_hyperparam_v0325_$RUN_ID}
LOG="$RUN_STATE_DIR"
DQ_REPORT_ROOT="logs/dq_reports/us_abcm_r3_daily_ablation_$RUN_ID"
SUITE=hyperparam_v0325
VARIANT=us_abcm_daily_r3_ohlcv_ohlc4_ex_atri
DIAGNOSTIC_SEEDS=990203
DIAGNOSTIC_SUMMARY_NAME=diagnostic_summary_seed_990203.json
CANDIDATES=(
  heads_n8
  hidden_h32
  hidden_h128
  dropout_d000
  dropout_d020
  lookback_lb20
  lookback_lb60
  lr_5e5
  lr_2e4
)
FROZEN_BASELINE=baseline_16x16_v0321
PACK_CANDIDATES=(heads_n8 lookback_lb20 lookback_lb60)

if [[ -z "${PY_BIN:-}" ]]; then
  echo "[us-r3-daily-ablation] 必须显式设置 PY_BIN=/lakebase/panyue/aqh/.venv/bin/python3" >&2
  exit 2
fi
if [[ "$PY_BIN" = /* ]]; then
  PY="$PY_BIN"
else
  PY="$PWD/$PY_BIN"
fi
[[ -x "$PY" ]] || {
  echo "[us-r3-daily-ablation] PY_BIN 不可执行: $PY" >&2
  exit 2
}

PROJECT_REAL=$(readlink -f "$PWD" || true)
PY_PARENT=$(cd "$(dirname "$PY")" && pwd -P)
PY_PATH="$PY_PARENT/$(basename "$PY")"
case "$PROJECT_REAL" in
  /lakebase/panyue/*) ;;
  *)
    echo "[us-r3-daily-ablation] 项目必须位于个人 Lakebase: $PROJECT_REAL" >&2
    exit 4
    ;;
esac
case "$PY_PATH" in
  "$PROJECT_REAL"/.venv/*) ;;
  *)
    echo "[us-r3-daily-ablation] PY_BIN 必须位于当前项目个人 .venv: $PY_PATH" >&2
    exit 4
    ;;
esac

export AQH_COMPAT_DIR="$PWD/$CLOUD"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"
export AQH_US_ABCM_ALLOW_TRAINING=1
export CUDA_DEVICE_ORDER=PCI_BUS_ID

for command_name in cmp cp flock nvidia-smi readlink sha256sum; do
  command -v "$command_name" >/dev/null || {
    echo "[us-r3-daily-ablation] 缺少运行命令: $command_name" >&2
    exit 2
  }
done

mkdir -p "$ROUND" "$LOG" "$DQ_REPORT_ROOT"
exec 9>"$ROUND/run_r3_2019_daily_hyperparam_v0325.lock"
flock -n 9 || {
  echo "[us-r3-daily-ablation] 已有 v0.3.25 master 持锁，拒绝重复启动" >&2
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

echo "[us-r3-daily-ablation] run_id=$RUN_ID python=$PY state=$RUN_STATE_DIR"

if [[ ! -f config/settings.yaml ]] || ! cmp -s "$DEPLOY_SETTINGS" config/settings.yaml; then
  echo "[us-r3-daily-ablation] config/settings.yaml 必须与 H20 部署配置一致" >&2
  exit 4
fi

EXPECTED_DATA_ROOT=${AQH_EXPECTED_DATA_ROOT:-/lakebase/panyue/aqh-data}
[[ -L .data ]] || {
  echo "[us-r3-daily-ablation] .data 必须是个人 Lakebase overlay 软链接" >&2
  exit 4
}
DATA_LINK=$(readlink .data || true)
[[ "$DATA_LINK" == "../aqh-data" ]] || {
  echo "[us-r3-daily-ablation] .data 必须指向 ../aqh-data，实际=$DATA_LINK" >&2
  exit 4
}
DATA_REAL=$(readlink -f .data || true)
EXPECTED_DATA_ROOT=$(readlink -f "$EXPECTED_DATA_ROOT" || true)
[[ -n "$DATA_REAL" && "$DATA_REAL" == "$EXPECTED_DATA_ROOT" ]] || {
  echo "[us-r3-daily-ablation] .data 指向错误: actual=$DATA_REAL expected=$EXPECTED_DATA_ROOT" >&2
  exit 4
}
case "$DATA_REAL" in
  /lakebase/panyue/*) ;;
  *)
    echo "[us-r3-daily-ablation] .data 不在个人 Lakebase: $DATA_REAL" >&2
    exit 4
    ;;
esac
[[ -d .data/matrix ]] || {
  echo "[us-r3-daily-ablation] matrix 目录不存在" >&2
  exit 4
}

"$PY" -c 'import datetime, pathlib, sitecustomize, sys; project=pathlib.Path.cwd().resolve(); assert pathlib.Path(sys.prefix).resolve() == (project/".venv").resolve(); expected=(pathlib.Path(__import__("os").environ["AQH_COMPAT_DIR"])/"sitecustomize.py").resolve(); assert pathlib.Path(sitecustomize.__file__).resolve() == expected; assert datetime.UTC is datetime.timezone.utc; import numpy, pandas, pyarrow, sqlalchemy, torch, yaml; assert sys.version_info[:2] == (3, 10); assert numpy.__version__ == "1.26.4"; assert pandas.__version__ == "2.2.3"; assert pyarrow.__version__ == "18.1.0"; assert sqlalchemy.__version__ == "2.0.49"; assert torch.__version__ == "2.3.0.3.post1+cu121"; assert torch.version.cuda == "12.1"'

mapfile -t GPU_INFO < <(
  nvidia-smi --query-gpu=index,name,uuid,memory.total --format=csv,noheader
)
if [[ "${#GPU_INFO[@]}" -ne 2 ]]; then
  echo "[us-r3-daily-ablation] 要求恰好 2 张 GPU，实际=${#GPU_INFO[@]}" >&2
  exit 4
fi
for line in "${GPU_INFO[@]}"; do
  [[ "$line" == *"H20"* ]] || {
    echo "[us-r3-daily-ablation] GPU 型号不是 H20: $line" >&2
    exit 4
  }
done
GPU_COMPUTE=$(nvidia-smi --query-compute-apps=pid,process_name,used_gpu_memory --format=csv,noheader,nounits)
[[ -z "$GPU_COMPUTE" ]] || {
  echo "[us-r3-daily-ablation] GPU 已有 compute 进程，拒绝叠加:" >&2
  printf '%s\n' "$GPU_COMPUTE" >&2
  exit 4
}

"$PY" - <<'PY'
import torch
assert torch.cuda.is_available()
assert torch.cuda.device_count() == 2
for index in range(2):
    assert "H20" in torch.cuda.get_device_name(index)
    assert torch.cuda.get_device_capability(index) >= (9, 0)
    value = (torch.ones(32, 32, device=index) @ torch.ones(32, 32, device=index)).sum()
    assert float(value.cpu()) == 32768.0
print("[us-r3-daily-ablation] torch CUDA smoke PASS")
PY

MOUNT_RESTARTS_BEFORE=unavailable
if command -v systemctl >/dev/null && systemctl show lakebase-mount.service >/dev/null 2>&1; then
  MOUNT_RESTARTS_BEFORE=$(systemctl show lakebase-mount.service -p NRestarts --value)
fi

{
  date -Is
  "$PY" -VV
  nvidia-smi --query-gpu=index,name,uuid,driver_version,memory.total --format=csv,noheader
  sha256sum "$0" "$TRAINER" "$EXP/factor_r1.py" "$EXP/factor.py" \
    "$DQ_VALIDATOR" factor/panyue/us_abcm_research/SPEC.md
} > "$LOG/environment.txt.tmp"
mv "$LOG/environment.txt.tmp" "$LOG/environment.txt"

echo "[us-r3-daily-ablation] 1/5 2019-scoped data gates"
"$PY" "$TRAINER" data-preflight --path daily --round r3 \
  --ablation heads_n8 \
  --require-start 2006-01-04 --require-through 2019-12-31 \
  2>&1 | tee "$LOG/data_preflight.log"
"$PY" "$DQ_VALIDATOR" \
  --matrix-root .data/matrix \
  --report-root "$DQ_REPORT_ROOT" \
  --required-through 2019-12-31 \
  --expected-required-sessions 3522 \
  2>&1 | tee "$LOG/full_matrix_dq.log"

echo "[us-r3-daily-ablation] 2/5 KNN parity and three isolated lookback packs"
export CUDA_VISIBLE_DEVICES=0
"$PY" "$TRAINER" knn-parity --path daily --round r3 \
  --ablation heads_n8 \
  --require-start 2006-01-04 --require-through 2019-12-31 \
  --end 2018-12-31 --days 520 --max-symbols 300

lookback_for_candidate() {
  case "$1" in
    lookback_lb20) printf '20\n' ;;
    lookback_lb60) printf '60\n' ;;
    *) printf '30\n' ;;
  esac
}

for candidate in "${PACK_CANDIDATES[@]}"; do
  lookback=$(lookback_for_candidate "$candidate")
  pack="$ROUND/cache/$SUITE/lookback_$lookback/pack_$VARIANT.pt"
  mkdir -p "$LOG/pack_$lookback"
  if [[ -f "$pack" ]]; then
    "$PY" "$TRAINER" verify-pack --path daily --round r3 \
      --ablation "$candidate" \
      --output "$LOG/pack_$lookback/verification.json"
  else
    "$PY" "$TRAINER" build-pack --path daily --round r3 \
      --ablation "$candidate" \
      --require-start 2006-01-04 --require-through 2019-12-31 \
      --knn-device cuda
    "$PY" "$TRAINER" verify-pack --path daily --round r3 \
      --ablation "$candidate" \
      --output "$LOG/pack_$lookback/verification.json"
  fi
done

run_lane() {
  local gpu_id=$1
  local lane=$2
  shift 2
  local candidate
  local candidate_log
  local summary
  export CUDA_VISIBLE_DEVICES="$gpu_id"
  for candidate in "$@"; do
    candidate_log="$LOG/$lane/$candidate"
    mkdir -p "$candidate_log"
    echo "[$lane/$candidate] selftest + P14 actual-data smoke on physical GPU$gpu_id"
    "$PY" "$TRAINER" selftest --path daily --round r3 --ablation "$candidate"
    "$PY" "$TRAINER" smoke --path daily --round r3 \
      --ablation "$candidate" --year 2019 \
      --max-symbols 300 --max-epochs 2 --max-train-days 60 --device cuda:0
    echo "[$lane/$candidate] 2019/S1 training"
    "$PY" "$TRAINER" dag --path daily --round r3 \
      --ablation "$candidate" \
      --years 2019 --seeds "$DIAGNOSTIC_SEEDS" \
      --max-parallel 1 --device cuda:0
    "$PY" "$TRAINER" verify --path daily --round r3 \
      --ablation "$candidate" \
      --years 2019 --seeds "$DIAGNOSTIC_SEEDS"
    echo "[$lane/$candidate] immediate 2019 diagnostic inference"
    "$PY" "$TRAINER" diagnostic-infer --path daily --round r3 \
      --ablation "$candidate" \
      --year 2019 --seeds "$DIAGNOSTIC_SEEDS" --device cuda:0
    summary="$ROUND/results/stage1_diagnostic/$SUITE/$candidate/$VARIANT/2019/$DIAGNOSTIC_SUMMARY_NAME"
    cp "$summary" "$candidate_log/$DIAGNOSTIC_SUMMARY_NAME"
  done
}

wait_children() {
  local rc=0
  local child_rc
  local pid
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
  return "$rc"
}

echo "[us-r3-daily-ablation] 3/5 launch four lanes: exactly 2 processes per H20"
mkdir -p "$LOG/gpu0_lane0" "$LOG/gpu0_lane1" "$LOG/gpu1_lane0" "$LOG/gpu1_lane1"
run_lane 0 gpu0_lane0 heads_n8 hidden_h32 lr_5e5 \
  > "$LOG/gpu0_lane0/lane.log" 2>&1 &
CHILD_PIDS+=("$!")
run_lane 0 gpu0_lane1 hidden_h128 dropout_d000 \
  > "$LOG/gpu0_lane1/lane.log" 2>&1 &
CHILD_PIDS+=("$!")
run_lane 1 gpu1_lane0 lookback_lb60 dropout_d020 \
  > "$LOG/gpu1_lane0/lane.log" 2>&1 &
CHILD_PIDS+=("$!")
run_lane 1 gpu1_lane1 lookback_lb20 lr_2e4 \
  > "$LOG/gpu1_lane1/lane.log" 2>&1 &
CHILD_PIDS+=("$!")
wait_children

echo "[us-r3-daily-ablation] 4/5 paired candidate report"
unset CUDA_VISIBLE_DEVICES
"$PY" "$TRAINER" ablation-report --path daily --round r3 \
  --output "$LOG/ablation_report.json"

echo "[us-r3-daily-ablation] 5/5 strict research-only boundary verification"
[[ ! -e "$ROUND/results/stage1_serving/$VARIANT/2019" ]] || {
  echo "[us-r3-daily-ablation] 禁止出现 2019 serving" >&2
  exit 4
}
for candidate in "${CANDIDATES[@]}"; do
  summary="$ROUND/results/stage1_diagnostic/$SUITE/$candidate/$VARIANT/2019/$DIAGNOSTIC_SUMMARY_NAME"
  [[ -s "$summary" ]] || {
    echo "[us-r3-daily-ablation] diagnostic summary 缺失: $summary" >&2
    exit 4
  }
done
[[ -s "$LOG/ablation_report.json" ]] || {
  echo "[us-r3-daily-ablation] ablation report 缺失" >&2
  exit 4
}

if [[ "$MOUNT_RESTARTS_BEFORE" != unavailable ]]; then
  MOUNT_RESTARTS_AFTER=$(systemctl show lakebase-mount.service -p NRestarts --value)
  [[ "$MOUNT_RESTARTS_AFTER" == "$MOUNT_RESTARTS_BEFORE" ]] || {
    echo "[us-r3-daily-ablation] Lakebase mount restart drift: $MOUNT_RESTARTS_BEFORE -> $MOUNT_RESTARTS_AFTER" >&2
    exit 4
  }
fi

"$PY" - "$ROUND" "$LOG/ablation_report.json" <<'PY'
from pathlib import Path
import json
import sys
round_dir = Path(sys.argv[1])
report = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
new_expected = {
    "heads_n8", "hidden_h32", "hidden_h128",
    "dropout_d000", "dropout_d020",
    "lookback_lb20", "lookback_lb60", "lr_5e5", "lr_2e4",
}
frozen = "baseline_16x16_v0321"
expected = new_expected | {frozen}
if report["formal_eligible"] or report["seed"] != 990203:
    raise SystemExit("report formal/seed boundary drift")
if set(report["candidates"]) != expected:
    raise SystemExit("report candidate set drift")
if set(report["new_training_candidates"]) != new_expected:
    raise SystemExit("new training candidate set drift")
if report["frozen_reference_candidates"] != [frozen]:
    raise SystemExit("frozen baseline identity drift")
if report["candidates"][frozen]["retrained"]:
    raise SystemExit("historical 16/16 must not be retrained")
if report["candidates"][frozen]["training_source"] != "historical_frozen_v0321":
    raise SystemExit("historical 16/16 provenance drift")
if report["head_policy"]["newly_trained"] != ["8/8"]:
    raise SystemExit("head training policy drift")
source_checkpoint = (
    round_dir / report["candidates"][frozen]["source_paths"]["checkpoint"]
)
if not source_checkpoint.is_file():
    raise SystemExit("historical 16/16 checkpoint missing")
root = round_dir / "results" / "stage1_diagnostic" / "hyperparam_v0325"
variant = "us_abcm_daily_r3_ohlcv_ohlc4_ex_atri"
for candidate in sorted(new_expected):
    path = root / candidate / variant / "2019" / "diagnostic_summary_seed_990203.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["seeds"] != [990203] or payload["aggregation"]["kind"] != "selected_seed":
        raise SystemExit(f"{candidate}: 不是 S1 selected_seed")
    if payload.get("ablation_id") != candidate:
        raise SystemExit(f"{candidate}: ablation identity drift")
print(
    "[us-r3-daily-ablation] verified",
    len(new_expected),
    "new daily/S1 candidates + frozen 16/16",
)
PY

echo "[us-r3-daily-ablation] ALL PASS — 9 new daily/S1 candidates + frozen 16/16 complete; weekly/2020/formal not started"
