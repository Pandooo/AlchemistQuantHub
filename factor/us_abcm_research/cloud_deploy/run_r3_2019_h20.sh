#!/usr/bin/env bash
# US ABCM 0.3.21: daily/weekly 2019-only S1 head-width ablation on 2x NVIDIA H20.
set -euo pipefail

cd "$(dirname "$0")/../../../.."

EXP=factor/panyue/us_abcm_research/exploration
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
ROUND=factor/panyue/us_abcm_research/rounds/r3
TRAINER="$EXP/train_r1.py"
DQ_VALIDATOR="$CLOUD/validate_required_matrices.py"
DEPLOY_SETTINGS="$CLOUD/settings.aliyuncs.yaml"
RUN_ID=${AQH_US_R3_2019_RUN_ID:-$(date +%Y%m%dT%H%M%S)}
RUN_STATE_DIR=${AQH_US_R3_2019_RUN_STATE_DIR:-$ROUND/logs/test_2019_h20_head_width_v0321_$RUN_ID}
LOG="$RUN_STATE_DIR"
DQ_REPORT_ROOT="logs/dq_reports/us_abcm_r3_2019_h20_$RUN_ID"
DIAGNOSTIC_SEEDS=990203
DIAGNOSTIC_SUMMARY_NAME=diagnostic_summary_seed_990203.json
HEAD_ABLATION_SUITE=head_width_v0321
HEAD_ABLATION_LIST="heads_a16_r16 heads_a8_r16 heads_a16_r8 heads_a8_r8"
HEAD_ABLATION_PREP=heads_a16_r16

if [[ -z "${PY_BIN:-}" ]]; then
  echo "[us-r3-2019] 必须显式设置 PY_BIN=/lakebase/panyue/aqh/.venv/bin/python3" >&2
  exit 2
fi
if [[ "$PY_BIN" = /* ]]; then
  PY="$PY_BIN"
else
  PY="$PWD/$PY_BIN"
fi
[[ -x "$PY" ]] || { echo "[us-r3-2019] PY_BIN 不可执行: $PY" >&2; exit 2; }

PROJECT_REAL=$(readlink -f "$PWD" || true)
PY_PARENT=$(cd "$(dirname "$PY")" && pwd -P)
PY_PATH="$PY_PARENT/$(basename "$PY")"
case "$PROJECT_REAL" in
  /lakebase/panyue/*) ;;
  *) echo "[us-r3-2019] 项目必须位于个人 Lakebase: $PROJECT_REAL" >&2; exit 4 ;;
esac
case "$PY_PATH" in
  "$PROJECT_REAL"/.venv/*) ;;
  *) echo "[us-r3-2019] PY_BIN 必须位于当前项目个人 .venv: $PY_PATH" >&2; exit 4 ;;
esac

export AQH_COMPAT_DIR="$PWD/$CLOUD"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"

for command_name in cmp flock nvidia-smi readlink sha256sum; do
  command -v "$command_name" >/dev/null || {
    echo "[us-r3-2019] 缺少运行命令: $command_name" >&2
    exit 2
  }
done

mkdir -p "$ROUND" "$LOG" "$DQ_REPORT_ROOT"
exec 9>"$ROUND/run_r3_2019_h20_head_width_v0321.lock"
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

if [[ ! -f config/settings.yaml ]] || ! cmp -s "$DEPLOY_SETTINGS" config/settings.yaml; then
  echo "[us-r3-2019] config/settings.yaml 必须与无密钥 H20 部署配置一致" >&2
  exit 4
fi

EXPECTED_DATA_ROOT=${AQH_EXPECTED_DATA_ROOT:-/lakebase/panyue/aqh-data}
if [[ ! -L .data ]]; then
  echo "[us-r3-2019] .data 必须是个人 Lakebase overlay 软链接" >&2
  exit 4
fi
DATA_LINK=$(readlink .data || true)
[[ "$DATA_LINK" == "../aqh-data" ]] || {
  echo "[us-r3-2019] .data 必须指向 ../aqh-data，实际=$DATA_LINK" >&2
  exit 4
}
DATA_REAL=$(readlink -f .data || true)
EXPECTED_DATA_ROOT=$(readlink -f "$EXPECTED_DATA_ROOT" || true)
[[ -n "$DATA_REAL" && "$DATA_REAL" == "$EXPECTED_DATA_ROOT" ]] || {
  echo "[us-r3-2019] .data 指向错误: actual=$DATA_REAL expected=$EXPECTED_DATA_ROOT" >&2
  exit 4
}
case "$DATA_REAL" in
  /lakebase/panyue/*) ;;
  *) echo "[us-r3-2019] .data 不在个人 Lakebase: $DATA_REAL" >&2; exit 4 ;;
esac
[[ -d .data/matrix ]] || { echo "[us-r3-2019] matrix 目录不存在" >&2; exit 4; }
echo "[us-r3-2019] Lakebase data root verified: $DATA_REAL"

"$PY" -c 'import datetime, os, pathlib, sitecustomize, sys; project=pathlib.Path.cwd().resolve(); expected_prefix=(project/".venv").resolve(); actual_prefix=pathlib.Path(sys.prefix).resolve(); assert actual_prefix == expected_prefix, (actual_prefix, expected_prefix); expected=(pathlib.Path(os.environ["AQH_COMPAT_DIR"])/"sitecustomize.py").resolve(); actual=pathlib.Path(sitecustomize.__file__).resolve(); assert actual == expected, (actual, expected); assert datetime.UTC is datetime.timezone.utc; import numpy, pandas, pyarrow, sqlalchemy, torch, yaml; assert sys.version_info[:2] == (3, 10), sys.version; assert numpy.__version__ == "1.26.4"; assert pandas.__version__ == "2.2.3"; assert pyarrow.__version__ == "18.1.0"; assert yaml.__version__ == "6.0.2"; assert sqlalchemy.__version__ == "2.0.49"; assert torch.__version__ == "2.3.0.3.post1+cu121"; assert torch.version.cuda == "12.1"; print("[us-r3-2019] H20 runtime packages verified", sys.version.split()[0], numpy.__version__, pandas.__version__, pyarrow.__version__, sqlalchemy.__version__, torch.__version__)'

mapfile -t GPU_INFO < <(nvidia-smi \
  --query-gpu=index,name,uuid,memory.total \
  --format=csv,noheader)
if [[ "${#GPU_INFO[@]}" -ne 2 ]]; then
  echo "[us-r3-2019] 要求恰好 2 张 GPU，实际=${#GPU_INFO[@]}" >&2
  printf '%s\n' "${GPU_INFO[@]}" >&2
  exit 4
fi
for line in "${GPU_INFO[@]}"; do
  if [[ "$line" != *"H20"* ]]; then
    echo "[us-r3-2019] GPU 型号不是 H20: $line" >&2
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
    assert "H20" in name, (index, name)
    assert capability >= (9, 0), (index, capability)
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
  "$PY" -c 'import datetime, numpy, pandas, pyarrow, sitecustomize, sqlalchemy, torch, yaml; print("sitecustomize", sitecustomize.__file__); print("UTC_identity", datetime.UTC is datetime.timezone.utc); print("numpy", numpy.__version__); print("pandas", pandas.__version__); print("pyarrow", pyarrow.__version__); print("yaml", yaml.__version__); print("sqlalchemy", sqlalchemy.__version__); print("torch", torch.__version__, "cuda", torch.version.cuda); print("devices", [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])'
  nvidia-smi --query-gpu=index,name,uuid,driver_version,memory.total --format=csv,noheader
  sha256sum "$0" "$AQH_COMPAT_DIR/sitecustomize.py" "$DEPLOY_SETTINGS" "$TRAINER" "$EXP/factor_r1.py" "$EXP/factor.py" "$DQ_VALIDATOR" factor/panyue/us_abcm_research/SPEC.md
} > "$LOG/environment.txt.tmp"
mv "$LOG/environment.txt.tmp" "$LOG/environment.txt"

echo "[us-r3-2019] 1/5 five-matrix metadata/footer preflight"
"$PY" "$TRAINER" data-preflight --path daily --round r3 \
  --head-ablation "$HEAD_ABLATION_PREP" \
  --require-start 2006-01-04 --require-through 2019-12-31 \
  2>&1 | tee "$LOG/data_preflight.log"

echo "[us-r3-2019] 2/5 2019-scoped full matrix DQ after ATRI research exclusion"
"$PY" "$DQ_VALIDATOR" \
  --matrix-root .data/matrix \
  --report-root "$DQ_REPORT_ROOT" \
  --required-through 2019-12-31 \
  --expected-required-sessions 3522 \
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
  pack="$ROUND/cache/$HEAD_ABLATION_SUITE/pack_${variant}.pt"
  mkdir -p "$path_log"
  export CUDA_DEVICE_ORDER=PCI_BUS_ID
  export CUDA_VISIBLE_DEVICES="$gpu_id"

  local head_ablation
  for head_ablation in $HEAD_ABLATION_LIST; do
    echo "[$path_name/$head_ablation] deterministic selftest"
    "$PY" "$TRAINER" selftest --path "$path_name" --round r3 \
      --head-ablation "$head_ablation"
  done

  echo "[$path_name] actual-data CPU/CUDA KNN parity"
  "$PY" "$TRAINER" knn-parity --path "$path_name" --round r3 \
    --head-ablation "$HEAD_ABLATION_PREP" \
    --require-start 2006-01-04 --require-through 2019-12-31 \
    --end 2018-12-31 --days 520 --max-symbols 300

  if [[ -f "$pack" ]]; then
    echo "[$path_name] pack 已存在，只允许当前 identity 验证通过后复用: $pack"
    "$PY" "$TRAINER" verify-pack --path "$path_name" --round r3 \
      --head-ablation "$HEAD_ABLATION_PREP" \
      --output "$path_log/pack_verification.json"
  else
    echo "[$path_name] build fresh schema-4 pack"
    "$PY" "$TRAINER" build-pack --path "$path_name" --round r3 \
      --head-ablation "$HEAD_ABLATION_PREP" \
      --require-start 2006-01-04 --require-through 2019-12-31 \
      --knn-device cuda
    "$PY" "$TRAINER" verify-pack --path "$path_name" --round r3 \
      --head-ablation "$HEAD_ABLATION_PREP" \
      --output "$path_log/pack_verification.json"
  fi

  for head_ablation in $HEAD_ABLATION_LIST; do
    echo "[$path_name/$head_ablation] P14 actual-data smoke on GPU$gpu_id"
    "$PY" "$TRAINER" smoke --path "$path_name" --round r3 \
      --head-ablation "$head_ablation" --year 2019 \
      --max-symbols 300 --max-epochs 2 --max-train-days 60 --device cuda:0
  done
}

run_parallel_stage() {
  local stage_name=$1
  shift
  local rc=0
  local child_rc
  CHILD_PIDS=()
  for command_text in "$@"; do
    bash -lc "set -euo pipefail; $command_text" &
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
export PY TRAINER ROUND LOG PROJECT_REAL HEAD_ABLATION_SUITE
export HEAD_ABLATION_LIST HEAD_ABLATION_PREP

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
  local variant
  local head_ablation
  local candidate_log
  local diagnostic_root
  variant=$(variant_for_path "$path_name")
  export CUDA_DEVICE_ORDER=PCI_BUS_ID
  export CUDA_VISIBLE_DEVICES="$gpu_id"
  export AQH_US_ABCM_ALLOW_TRAINING=1

  for head_ablation in $HEAD_ABLATION_LIST; do
    candidate_log="$path_log/$head_ablation"
    diagnostic_root="$ROUND/results/stage1_diagnostic/$HEAD_ABLATION_SUITE/$head_ablation/$variant/2019"
    mkdir -p "$candidate_log"
    echo "[$path_name/$head_ablation] 2019-only S1 training (seed=$DIAGNOSTIC_SEEDS) on GPU$gpu_id"
    "$PY" "$TRAINER" dag --path "$path_name" --round r3 \
      --head-ablation "$head_ablation" \
      --years 2019 --seeds "$DIAGNOSTIC_SEEDS" --max-parallel 1 --device cuda:0
    "$PY" "$TRAINER" verify --path "$path_name" --round r3 \
      --head-ablation "$head_ablation" \
      --years 2019 --seeds "$DIAGNOSTIC_SEEDS"

    echo "[$path_name/$head_ablation] 2019 research S1 diagnostic inference"
    "$PY" "$TRAINER" diagnostic-infer --path "$path_name" --round r3 \
      --head-ablation "$head_ablation" \
      --year 2019 --seeds "$DIAGNOSTIC_SEEDS" --device cuda:0
    cp "$diagnostic_root/$DIAGNOSTIC_SUMMARY_NAME" \
      "$candidate_log/$DIAGNOSTIC_SUMMARY_NAME"
  done
  "$PY" "$TRAINER" head-ablation-report --path "$path_name" --round r3 \
    --output "$path_log/head_ablation_report.json"
}
export -f train_and_diagnose_path
export AQH_US_ABCM_ALLOW_TRAINING=1 DIAGNOSTIC_SEEDS DIAGNOSTIC_SUMMARY_NAME

echo "[us-r3-2019] 4/5 daily and weekly S1 training + immediate inference"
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
  for head_ablation in $HEAD_ABLATION_LIST; do
    summary="$ROUND/results/stage1_diagnostic/$HEAD_ABLATION_SUITE/$head_ablation/$variant/2019/$DIAGNOSTIC_SUMMARY_NAME"
    [[ -s "$summary" ]] || {
      echo "[$path_name/$head_ablation] diagnostic summary 缺失: $summary" >&2
      exit 4
    }
  done
  [[ -s "$LOG/$path_name/head_ablation_report.json" ]] || {
    echo "[$path_name] head ablation report 缺失" >&2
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
root = Path(sys.argv[1]) / "results" / "stage1_diagnostic" / "head_width_v0321"
expected = {
    "heads_a16_r16": (16, 16),
    "heads_a8_r16": (8, 16),
    "heads_a16_r8": (16, 8),
    "heads_a8_r8": (8, 8),
}
for path_name, variant in (
    ("daily", "us_abcm_daily_r3_ohlcv_ohlc4_ex_atri"),
    ("weekly", "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"),
):
    for candidate, counts in expected.items():
        payload = json.loads((root / candidate / variant / "2019" / "diagnostic_summary_seed_990203.json").read_text(encoding="utf-8"))
        if payload["seeds"] != [990203] or payload["aggregation"]["kind"] != "selected_seed":
            raise SystemExit(f"{path_name}/{candidate}: 不是 S1 single-seed summary")
        if payload.get("ablation_id") != candidate:
            raise SystemExit(f"{path_name}/{candidate}: ablation identity 漂移")
        if (payload.get("alpha_count"), payload.get("risk_count")) != counts:
            raise SystemExit(f"{path_name}/{candidate}: head count 漂移")
        print(path_name, candidate, "selected_seed_ic20", payload["aggregation"]["ic20"])
PY

echo "[us-r3-2019] ALL PASS — 2019 S1 2x2 head ablation complete; 2020 not started"
