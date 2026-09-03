#!/usr/bin/env bash
# R4 Daily/Intraday 8/8 continuation on one two-GPU execution plane.
#
# This file is intentionally host-local.  asset001 (H20 Pod) and asset002
# (RTX PRO 5000 host) each run one thin wrapper and coordinate only through
# the shared /lakebase filesystem.  It never assumes that CUDA device IDs are
# globally meaningful across the two machines.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$(cd "$SCRIPT_DIR/../../../../../.." && pwd)"

: "${AQH_R4_EXECUTION_PLANE:?wrapper must set AQH_R4_EXECUTION_PLANE}"
: "${AQH_R4_EXPECTED_GPU_PATTERN:?wrapper must set AQH_R4_EXPECTED_GPU_PATTERN}"
: "${AQH_R4_LAUNCH_ID:?both execution planes must share one AQH_R4_LAUNCH_ID}"
PLANE=$AQH_R4_EXECUTION_PLANE
EXPECTED_GPU_PATTERN=$AQH_R4_EXPECTED_GPU_PATTERN
LAUNCH_ID=$AQH_R4_LAUNCH_ID
case "$PLANE" in
  h20|rtx5000) ;;
  *) echo "[r4-$PLANE] unknown execution plane" >&2; exit 2 ;;
esac
[[ "$LAUNCH_ID" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{7,79}$ ]] || {
  echo "[r4-$PLANE] invalid AQH_R4_LAUNCH_ID" >&2
  exit 2
}
export AQH_EXECUTION_PLANE="$PLANE"
export AQH_R4_LAUNCH_ID="$LAUNCH_ID"

if [[ -n "${PY_BIN:-}" ]]; then
  PY=$PY_BIN
elif [[ -x /environment/miniconda3/bin/python ]]; then
  PY=/environment/miniconda3/bin/python
elif [[ -x .venv/bin/python3 ]]; then
  PY=.venv/bin/python3
else
  PY=python3
fi
[[ -x "$PY" ]] || {
  echo "[r4-$PLANE] Python runtime is not executable: $PY" >&2
  exit 2
}

EXP=factor/panyue/abcm_research/exploration
RUNTIME=$EXP/runtime/aliyuncs
ROUND=factor/panyue/abcm_research/rounds/r4
R3_ROUND=factor/panyue/abcm_research/rounds/r3
TRAINER=$EXP/train_r2.py
FACTOR=$EXP/factor_r2.py
COORD=$ROUND/deployment/r4_four_gpu_schedule.py
LOG=$ROUND/logs/daily_intraday_${LAUNCH_ID}_${PLANE}
BENCHMARK_ROOT=$ROUND/results/gpu_benchmark/$LAUNCH_ID
STATE=$ROUND/results/daily_intraday_coordination/$LAUNCH_ID
WAIT_TIMEOUT=${AQH_R4_COORDINATION_TIMEOUT_SECONDS:-172800}
TRAIN_YEARS=2017-2026
FORMAL_YEARS=2018-2026
mkdir -p "$LOG" "$BENCHMARK_ROOT" "$STATE"

export AQH_COMPAT_DIR="$PWD/$RUNTIME"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"
unset AQH_FACTOR_ROUND_DIR

command -v flock >/dev/null || {
  echo "[r4-$PLANE] missing flock; refusing an unlocked launch" >&2
  exit 2
}
exec 9>"$ROUND/run_r4_daily_intraday_${PLANE}.lock"
flock -n 9 || {
  echo "[r4-$PLANE] this execution plane already has a master lock" >&2
  exit 3
}

atomic_scalar() {
  local value=$1 target=$2 tmp
  tmp="${target}.tmp.$$"
  printf '%s\n' "$value" > "$tmp"
  mv "$tmp" "$target"
}

PID_FILE=$ROUND/run_r4_daily_intraday_${PLANE}.pid
EXIT_FILE=$ROUND/run_r4_daily_intraday_${PLANE}.exitcode
atomic_scalar "$$" "$PID_FILE"
atomic_scalar 255 "$EXIT_FILE"

ACTIVE_SAMPLER=""
on_exit() {
  local rc=$?
  if [[ -n "$ACTIVE_SAMPLER" ]] && kill -0 "$ACTIVE_SAMPLER" 2>/dev/null; then
    kill "$ACTIVE_SAMPLER" 2>/dev/null || true
    wait "$ACTIVE_SAMPLER" 2>/dev/null || true
  fi
  atomic_scalar "$rc" "$EXIT_FILE"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

variant_for_path() {
  case "$1" in
    daily) echo daily_r4_alpha8_risk8 ;;
    intraday) echo intraday30m_r4_alpha8_risk8 ;;
    *) return 2 ;;
  esac
}

pack_for_path() {
  case "$1" in
    daily) echo "$PWD/$R3_ROUND/cache/pack_daily_r3_faithful.pt" ;;
    intraday) echo "$PWD/$R3_ROUND/cache/pack_intraday30m_r3_faithful.pt" ;;
    *) return 2 ;;
  esac
}

seed_for_gpu() {
  local gpu=$1
  case "$PLANE:$gpu" in
    h20:0) echo 990203 ;;
    h20:1) echo 3407 ;;
    rtx5000:0) echo 1729 ;;
    rtx5000:1) echo 1447 ;;
    *) return 2 ;;
  esac
}

run_trainer() {
  local path=$1
  shift
  local pack
  pack=$(pack_for_path "$path")
  [[ -s "$pack" ]] || {
    echo "[r4-$PLANE] missing immutable R3 pack for $path: $pack" >&2
    return 4
  }
  AQH_R4_PACK_PATH="$pack" "$PY" "$TRAINER" "$@"
}

mark() {
  local output=$1 stage=$2 plane=$3 path=$4 plan
  shift 4
  local -a args=(marker --output "$output" --stage "$stage" --plane "$plane"
    --launch-id "$LAUNCH_ID")
  [[ -n "$path" ]] && args+=(--path "$path")
  for plan in "$@"; do
    args+=(--plan "$plan")
  done
  "$PY" "$COORD" "${args[@]}"
}

wait_for_marker() {
  local label=$1 output=$2 stage=$3 plane=$4 path=$5 plan
  shift 5
  local -a args=(validate-marker --input "$output" --stage "$stage"
    --plane "$plane" --launch-id "$LAUNCH_ID")
  [[ -n "$path" ]] && args+=(--path "$path")
  for plan in "$@"; do
    args+=(--plan "$plan")
  done
  local started now last_report
  started=$(date +%s)
  last_report=0
  while true; do
    if [[ -s "$output" ]]; then
      "$PY" "$COORD" "${args[@]}" >/dev/null
      return 0
    fi
    now=$(date +%s)
    if (( now - started >= WAIT_TIMEOUT )); then
      echo "[r4-$PLANE] timeout waiting for $label" >&2
      return 7
    fi
    if (( now - last_report >= 60 )); then
      echo "[r4-$PLANE] waiting for $label; elapsed=$((now-started))s"
      last_report=$now
    fi
    sleep 15
  done
}

wait_for_files() {
  local label=$1
  shift
  local started now last_report missing file
  started=$(date +%s)
  last_report=0
  while true; do
    missing=0
    for file in "$@"; do
      [[ -s "$file" ]] || missing=$((missing + 1))
    done
    (( missing == 0 )) && return 0
    now=$(date +%s)
    if (( now - started >= WAIT_TIMEOUT )); then
      echo "[r4-$PLANE] timeout waiting for $label; missing=$missing" >&2
      return 7
    fi
    if (( now - last_report >= 60 )); then
      echo "[r4-$PLANE] waiting for $label; missing=$missing elapsed=$((now-started))s"
      last_report=$now
    fi
    sleep 15
  done
}

EXPECTED_PROJECT_DATA_ROOT=${AQH_EXPECTED_PROJECT_DATA_ROOT:-/lakebase/panyue/aqh-data}
EXPECTED_RAW_ROOT=${AQH_EXPECTED_RAW_ROOT:-/lakebase/data/raw}
[[ -L .data ]] || { echo "[r4-$PLANE] .data must be a Lakebase symlink" >&2; exit 4; }
ACTUAL_PROJECT_DATA_ROOT=$(readlink -f .data)
EXPECTED_PROJECT_DATA_ROOT=$(readlink -f "$EXPECTED_PROJECT_DATA_ROOT")
ACTUAL_RAW_ROOT=$(readlink -f .data/raw)
EXPECTED_RAW_ROOT=$(readlink -f "$EXPECTED_RAW_ROOT")
[[ "$ACTUAL_PROJECT_DATA_ROOT" == "$EXPECTED_PROJECT_DATA_ROOT" ]] || {
  echo "[r4-$PLANE] .data identity mismatch: $ACTUAL_PROJECT_DATA_ROOT != $EXPECTED_PROJECT_DATA_ROOT" >&2
  exit 4
}
[[ -L .data/raw && "$ACTUAL_RAW_ROOT" == "$EXPECTED_RAW_ROOT" ]] || {
  echo "[r4-$PLANE] public raw identity mismatch: $ACTUAL_RAW_ROOT != $EXPECTED_RAW_ROOT" >&2
  exit 4
}

# Historical R4 Weekly is immutable input.  Its old master pid/exit files are
# disposable runtime state and may legitimately have been cleaned after the
# completed run; only the exact-set artifact gate below is authoritative.
# This continuation has separate locks/pid/exit markers and never sends the
# Weekly path to the trainer.
"$PY" "$COORD" weekly-gate --round-dir "$ROUND" \
  --output "$STATE/weekly_frozen.json" > "$LOG/weekly_gate_start.json"

INVENTORY=$BENCHMARK_ROOT/inventory_${PLANE}.json
"$PY" "$COORD" inventory --plane "$PLANE" \
  --expected-pattern "$EXPECTED_GPU_PATTERN" --output "$INVENTORY" \
  > "$LOG/inventory.json"

# A benchmark must measure one clean owner per physical device.  Existing
# foreign CUDA clients would make the telemetry unusable, so fail closed.
mapfile -t ACTIVE_CUDA_PIDS < <(
  nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits 2>/dev/null \
    | sed '/^[[:space:]]*$/d' | sort -u
)
if (( ${#ACTIVE_CUDA_PIDS[@]} > 0 )); then
  echo "[r4-$PLANE] foreign CUDA processes present before benchmark: ${ACTIVE_CUDA_PIDS[*]}" >&2
  exit 4
fi

{
  date -Is
  "$PY" -VV
  "$PY" -c 'import numpy, pandas, pyarrow, torch; print("numpy", numpy.__version__); print("pandas", pandas.__version__); print("pyarrow", pyarrow.__version__); print("torch", torch.__version__, "cuda", torch.version.cuda)'
  nvidia-smi --query-gpu=index,name,uuid,pci.bus_id,driver_version,memory.total --format=csv,noheader
  sha256sum "$TRAINER" "$EXP/factor_r2.py" "$COORD"
} > "$LOG/environment.txt.tmp"
mv "$LOG/environment.txt.tmp" "$LOG/environment.txt"

for path in daily intraday; do
  PACK_VERIFICATION=$STATE/pack_${path}_${PLANE}.json
  run_trainer "$path" data-preflight --path "$path" --round r4 \
    > "$LOG/data_preflight_${path}.log" 2>&1
  run_trainer "$path" verify-pack --path "$path" --round r4 \
    --output "$PACK_VERIFICATION" \
    > "$LOG/verify_pack_${path}.log" 2>&1
  for gpu in 0 1; do
    CUDA_VISIBLE_DEVICES=$gpu AQH_PHYSICAL_GPU_INDEX=$gpu \
      run_trainer "$path" device-probe --path "$path" --round r4 --device cuda:0 \
      > "$LOG/device_probe_${path}_gpu${gpu}.log" 2>&1
  done
done

benchmark_path() {
  local path=$1 variant sampler_csv gpu seed checkpoint summary worker_log
  local rc pid
  local -a benchmark_pids=()
  variant=$(variant_for_path "$path")
  mkdir -p "$BENCHMARK_ROOT/$path"
  sampler_csv=$BENCHMARK_ROOT/$path/nvidia_${PLANE}.csv
  PACK_VERIFICATION=$STATE/pack_${path}_${PLANE}.json

  for gpu in 0 1; do
    seed=$(seed_for_gpu "$gpu")
    checkpoint=$ROUND/checkpoints/stage1/$variant/2017/seed_${seed}.pt
    summary=$BENCHMARK_ROOT/$path/summary_${PLANE}_gpu${gpu}.json
    if [[ -s "$summary" ]]; then
      [[ -s "$checkpoint" ]] || {
        echo "[r4-$PLANE] benchmark summary exists without checkpoint: $summary" >&2
        return 5
      }
      "$PY" "$COORD" validate-summary --plane "$PLANE" --path "$path" \
        --gpu "$gpu" --seed "$seed" --inventory "$INVENTORY" \
        --nvidia-csv "$sampler_csv" --checkpoint "$checkpoint" \
        --launch-id "$LAUNCH_ID" --pack-verification "$PACK_VERIFICATION" \
        --trainer "$TRAINER" --factor "$FACTOR" --coordinator "$COORD" \
        --output "$summary" > "$LOG/validate_summary_${path}_gpu${gpu}.json"
    elif [[ -e "$checkpoint" ]]; then
      echo "[r4-$PLANE] 2017 checkpoint exists without telemetry summary; refusing an unverifiable benchmark: $checkpoint" >&2
      return 5
    fi
  done
  if [[ -s "$BENCHMARK_ROOT/$path/summary_${PLANE}_gpu0.json" && \
        -s "$BENCHMARK_ROOT/$path/summary_${PLANE}_gpu1.json" ]]; then
    echo "[r4-$PLANE] reuse completed $path benchmark summaries"
    return 0
  fi

  : > "$sampler_csv"
  nvidia-smi \
    --query-gpu=timestamp,index,name,uuid,memory.total,memory.used,utilization.gpu \
    --format=csv,noheader,nounits -l 2 >> "$sampler_csv" 2>&1 &
  ACTIVE_SAMPLER=$!

  run_benchmark_owner() {
    local local_gpu=$1 local_seed start_ts end_ts local_summary local_checkpoint
    local_seed=$(seed_for_gpu "$local_gpu")
    local_summary=$BENCHMARK_ROOT/$path/summary_${PLANE}_gpu${local_gpu}.json
    local_checkpoint=$ROUND/checkpoints/stage1/$variant/2017/seed_${local_seed}.pt
    start_ts=$(date +%s)
    run_trainer "$path" dag --path "$path" --round r4 --years 2017 \
      --seeds "$local_seed" --max-parallel 1 --gpu-ids "$local_gpu"
    end_ts=$(date +%s)
    "$PY" "$COORD" summarize --plane "$PLANE" --path "$path" \
      --gpu "$local_gpu" --seed "$local_seed" \
      --start-ts "$start_ts" --end-ts "$end_ts" \
      --inventory "$INVENTORY" --nvidia-csv "$sampler_csv" \
      --checkpoint "$local_checkpoint" --launch-id "$LAUNCH_ID" \
      --pack-verification "$PACK_VERIFICATION" --trainer "$TRAINER" \
      --factor "$FACTOR" --coordinator "$COORD" --output "$local_summary"
  }

  for gpu in 0 1; do
    summary=$BENCHMARK_ROOT/$path/summary_${PLANE}_gpu${gpu}.json
    if [[ ! -s "$summary" ]]; then
      run_benchmark_owner "$gpu" > "$LOG/benchmark_${path}_gpu${gpu}.log" 2>&1 &
      benchmark_pids+=("$!")
    fi
  done
  (( ${#benchmark_pids[@]} > 0 )) || {
    kill "$ACTIVE_SAMPLER" 2>/dev/null || true
    wait "$ACTIVE_SAMPLER" 2>/dev/null || true
    ACTIVE_SAMPLER=""
    return 0
  }
  rc=0
  set +e
  for pid in "${benchmark_pids[@]}"; do
    wait "$pid" || rc=1
  done
  set -e
  kill "$ACTIVE_SAMPLER" 2>/dev/null || true
  wait "$ACTIVE_SAMPLER" 2>/dev/null || true
  ACTIVE_SAMPLER=""
  if (( rc != 0 )); then
    echo "[r4-$PLANE] one or more $path benchmark owners failed" >&2
    return 5
  fi
}

plan_path() {
  local path=$1
  PLAN=$BENCHMARK_ROOT/$path/plan.json
  wait_for_files "$path four-device benchmark barrier" \
    "$BENCHMARK_ROOT/$path/summary_h20_gpu0.json" \
    "$BENCHMARK_ROOT/$path/summary_h20_gpu1.json" \
    "$BENCHMARK_ROOT/$path/summary_rtx5000_gpu0.json" \
    "$BENCHMARK_ROOT/$path/summary_rtx5000_gpu1.json"
  (
    flock -x 8
    if [[ ! -s "$PLAN" ]]; then
      "$PY" "$COORD" plan --path "$path" \
        --benchmark-root "$BENCHMARK_ROOT" --launch-id "$LAUNCH_ID" \
        --output "$PLAN" \
        > "$LOG/plan_${path}.json"
    fi
  ) 8>"${PLAN}.lock"
  [[ -s "$PLAN" ]] || { echo "[r4-$PLANE] plan was not committed: $PLAN" >&2; return 5; }
  "$PY" "$COORD" validate-plan --path "$path" \
    --benchmark-root "$BENCHMARK_ROOT" --launch-id "$LAUNCH_ID" \
    --output "$PLAN" > "$LOG/validate_plan_${path}.json"
}

train_plan() {
  local path=$1 plan=$2 gpu slot task_path seed years pack pid rc
  local -a pids=()
  while IFS=$'\t' read -r gpu slot; do
    [[ -n "$gpu" ]] || continue
    (
      while IFS=$'\t' read -r task_path seed years; do
        [[ -n "$task_path" ]] || continue
        pack=$(pack_for_path "$task_path")
        AQH_R4_PACK_PATH="$pack" "$PY" "$TRAINER" dag \
          --path "$task_path" --round r4 --years "$years" \
          --seeds "$seed" --max-parallel 1 --gpu-ids "$gpu"
      done < <("$PY" "$COORD" tasks --plan "$plan" --plane "$PLANE" \
        --gpu "$gpu" --slot "$slot" --launch-id "$LAUNCH_ID")
    ) > "$LOG/train_${path}_gpu${gpu}_slot${slot}.log" 2>&1 &
    pids+=("$!")
  done < <("$PY" "$COORD" slots --plan "$plan" --plane "$PLANE" \
    --launch-id "$LAUNCH_ID")
  (( ${#pids[@]} > 0 )) || { echo "[r4-$PLANE] plan has no local training slots" >&2; return 5; }
  rc=0
  set +e
  for pid in "${pids[@]}"; do
    wait "$pid" || rc=1
  done
  set -e
  (( rc == 0 )) || { echo "[r4-$PLANE] one or more $path training slots failed" >&2; return 5; }
}

infer_plan() {
  local path=$1 plan=$2 gpu years pid rc pack
  local -a pids=()
  pack=$(pack_for_path "$path")
  while IFS=$'\t' read -r gpu years; do
    [[ -n "$gpu" ]] || continue
    CUDA_VISIBLE_DEVICES=$gpu AQH_PHYSICAL_GPU_INDEX=$gpu AQH_R4_PACK_PATH="$pack" \
      "$PY" "$TRAINER" infer --path "$path" --round r4 \
      --years "$years" --device cuda:0 \
      > "$LOG/infer_${path}_gpu${gpu}.log" 2>&1 &
    pids+=("$!")
  done < <("$PY" "$COORD" inference --plan "$plan" --plane "$PLANE" \
    --launch-id "$LAUNCH_ID")
  (( ${#pids[@]} == 2 )) || {
    echo "[r4-$PLANE] inference plan must assign both local GPUs" >&2
    return 6
  }
  rc=0
  set +e
  for pid in "${pids[@]}"; do
    wait "$pid" || rc=1
  done
  set -e
  (( rc == 0 )) || { echo "[r4-$PLANE] one or more $path inference workers failed" >&2; return 6; }
}

for path in daily intraday; do
  benchmark_path "$path"
  plan_path "$path"
  if [[ "$path" == daily ]]; then
    DAILY_PLAN=$PLAN
  else
    INTRADAY_PLAN=$PLAN
  fi

  CUDA_VISIBLE_DEVICES=0 AQH_PHYSICAL_GPU_INDEX=0 \
    run_trainer "$path" checkpoint-probe --path "$path" --round r4 \
      --years 2017 --seeds 990203,3407,1729,1447 --device cuda:0 \
      > "$LOG/checkpoint_probe_${path}.log" 2>&1
  mark "$STATE/${path}_compat_${PLANE}.json" \
    "${path}_cross_runtime_compat" "$PLANE" "$path" "$PLAN"
  wait_for_marker "$path H20 compatibility" \
    "$STATE/${path}_compat_h20.json" "${path}_cross_runtime_compat" \
    h20 "$path" "$PLAN"
  wait_for_marker "$path RTX compatibility" \
    "$STATE/${path}_compat_rtx5000.json" "${path}_cross_runtime_compat" \
    rtx5000 "$path" "$PLAN"

  train_plan "$path" "$PLAN"
  mark "$STATE/${path}_training_${PLANE}.json" "${path}_training_done" \
    "$PLANE" "$path" "$PLAN"
  wait_for_marker "$path H20 training" \
    "$STATE/${path}_training_h20.json" "${path}_training_done" \
    h20 "$path" "$PLAN"
  wait_for_marker "$path RTX training" \
    "$STATE/${path}_training_rtx5000.json" "${path}_training_done" \
    rtx5000 "$path" "$PLAN"

  if [[ "$PLANE" == h20 ]]; then
    run_trainer "$path" verify --path "$path" --round r4 --years "$TRAIN_YEARS" \
      > "$LOG/verify_${path}.log" 2>&1
    mark "$STATE/${path}_checkpoint_gate.json" "${path}_checkpoint_gate" \
      h20 "$path" "$PLAN"
  else
    wait_for_marker "$path checkpoint gate" \
      "$STATE/${path}_checkpoint_gate.json" "${path}_checkpoint_gate" \
      h20 "$path" "$PLAN"
  fi

  infer_plan "$path" "$PLAN"
  mark "$STATE/${path}_inference_${PLANE}.json" "${path}_inference_done" \
    "$PLANE" "$path" "$PLAN"
  wait_for_marker "$path H20 inference" \
    "$STATE/${path}_inference_h20.json" "${path}_inference_done" \
    h20 "$path" "$PLAN"
  wait_for_marker "$path RTX inference" \
    "$STATE/${path}_inference_rtx5000.json" "${path}_inference_done" \
    rtx5000 "$path" "$PLAN"

  if [[ "$PLANE" == h20 ]]; then
    run_trainer "$path" verify-serving --path "$path" --round r4 \
      --years "$TRAIN_YEARS" > "$LOG/verify_serving_${path}.log" 2>&1
    run_trainer "$path" formal --path "$path" --round r4 \
      --years "$FORMAL_YEARS" > "$LOG/formal_${path}.log" 2>&1
    mark "$STATE/${path}_formal_gate.json" "${path}_formal_gate" \
      h20 "$path" "$PLAN"
  else
    wait_for_marker "$path formal gate" \
      "$STATE/${path}_formal_gate.json" "${path}_formal_gate" \
      h20 "$path" "$PLAN"
  fi
done

if [[ "$PLANE" == h20 ]]; then
  # Prove that this continuation did not mutate/retrain the historical Weekly
  # lineage, then commit one exact-set Stage-1 gate for all three paths.
  "$PY" "$COORD" weekly-gate --round-dir "$ROUND" \
    --output "$STATE/weekly_frozen.json" > "$LOG/weekly_gate_end.json"
  "$PY" "$COORD" stage1-gate --round-dir "$ROUND" \
    --launch-id "$LAUNCH_ID" --daily-plan "$DAILY_PLAN" \
    --intraday-plan "$INTRADAY_PLAN" \
    --output "$ROUND/results/stage1_gate.json" > "$LOG/stage1_gate.json"
  mark "$STATE/final_gate.json" final_stage1_gate h20 "" \
    "$DAILY_PLAN" "$INTRADAY_PLAN"
else
  wait_for_marker "final R4 Stage-1 gate" "$STATE/final_gate.json" \
    final_stage1_gate h20 "" "$DAILY_PLAN" "$INTRADAY_PLAN"
fi

echo "[r4-$PLANE] COMPLETE: Daily/Intraday continuation; historical Weekly unchanged"
