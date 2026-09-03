#!/usr/bin/env bash
# r3 Stage-2 ECS 段：并行 LightGBM 双树、28 score inventory、7 core 正式候选、40 项统一回测。
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$(cd "$SCRIPT_DIR/../../../../../.." && pwd)"

if [[ -n "${ECS_PY_BIN:-}" ]]; then
  PY="$ECS_PY_BIN"
elif [[ -x /root/.venvs/aqh-cpu/bin/python ]]; then
  PY=/root/.venvs/aqh-cpu/bin/python
elif [[ -x .venv-ecs/bin/python3 ]]; then
  PY=.venv-ecs/bin/python3
elif [[ -x .venv_ecs/bin/python3 ]]; then
  PY=.venv_ecs/bin/python3
elif [[ -x .venv/bin/python3 ]]; then
  PY=.venv/bin/python3
else
  PY=python3
fi

POST=factor/panyue/abcm_research/exploration/postprocess_r3.py
BACKTEST=factor/panyue/abcm_research/exploration/backtest_r3.py
ROUND=factor/panyue/abcm_research/rounds/r3
LOG="$ROUND/logs/postprocess_ecs"
mkdir -p "$LOG"

export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"

command -v flock >/dev/null || { echo "[r3-post-ecs] 缺 flock" >&2; exit 2; }
exec 9>"$ROUND/run_r3_postprocess_ecs.lock"
flock -n 9 || { echo "[r3-post-ecs] 已有 ECS postprocess master 持锁" >&2; exit 3; }

echo "$$" > "$ROUND/run_r3_postprocess_ecs.pid.tmp"
mv "$ROUND/run_r3_postprocess_ecs.pid.tmp" "$ROUND/run_r3_postprocess_ecs.pid"
echo 255 > "$ROUND/run_r3_postprocess_ecs.exitcode.tmp"
mv "$ROUND/run_r3_postprocess_ecs.exitcode.tmp" "$ROUND/run_r3_postprocess_ecs.exitcode"
on_exit() {
  local rc=$?
  echo "$rc" > "$ROUND/run_r3_postprocess_ecs.exitcode.tmp"
  mv "$ROUND/run_r3_postprocess_ecs.exitcode.tmp" "$ROUND/run_r3_postprocess_ecs.exitcode"
}
trap on_exit EXIT

EXPECTED_DATA_ROOT=${AQH_EXPECTED_DATA_ROOT:-/lakebase/panyue/aqh-data}
[[ -L .data ]] || { echo "[r3-post-ecs] .data 必须是 Lakebase 软链接" >&2; exit 4; }
ACTUAL_DATA_ROOT=$(readlink -f .data)
EXPECTED_DATA_ROOT=$(readlink -f "$EXPECTED_DATA_ROOT")
[[ -n "$ACTUAL_DATA_ROOT" && -n "$EXPECTED_DATA_ROOT" && \
   "$ACTUAL_DATA_ROOT" == "$EXPECTED_DATA_ROOT" ]] || {
  echo "[r3-post-ecs] .data 身份不符: $ACTUAL_DATA_ROOT != $EXPECTED_DATA_ROOT" >&2
  exit 4
}

[[ "$(cat "$ROUND/run_r3_postprocess_gpu.exitcode" 2>/dev/null || true)" == 0 ]] || {
  echo "[r3-post-ecs] GPU LONG 阶段未以 0 完成" >&2
  exit 4
}
LONG_ROOT="$ROUND/cache/postprocess_r3/long"
LONG_COUNT=0
for path in weekly daily intraday; do
  for model_year in {2017..2026}; do
    for seed in 990203 1729 42 1447 3407; do
      for calendar_year in $(seq $((model_year - 11)) "$model_year"); do
        [[ -s "$LONG_ROOT/$path/model_year=$model_year/seed=$seed/calendar_year=$calendar_year/manifest.json" ]] \
          && LONG_COUNT=$((LONG_COUNT + 1))
      done
    done
  done
done
[[ "$LONG_COUNT" == 1800 ]] || {
  echo "[r3-post-ecs] LONG chunk 不完整" >&2
  exit 4
}

CPU_COUNT=$(getconf _NPROCESSORS_ONLN)
MEM_KB=$(awk '/MemTotal:/ {print $2}' /proc/meminfo)
HUAYUAN_YEARS=(2018 2019 2020 2021 2022 2023 2024 2025 2026)
TREE_PROCESSES=$(( 1 + ${#HUAYUAN_YEARS[@]} ))
TREE_THREADS=${AQH_R3_TREE_THREADS:-$(( CPU_COUNT / TREE_PROCESSES ))}
(( TREE_THREADS >= 1 )) || TREE_THREADS=1
echo "[r3-post-ecs] python=$PY cpu=$CPU_COUNT mem_kb=$MEM_KB tree_processes=$TREE_PROCESSES threads_each=$TREE_THREADS"
"$PY" -c 'import lightgbm, numpy, pandas, pyarrow, rqalpha; print("runtime", lightgbm.__version__, numpy.__version__, pandas.__version__, pyarrow.__version__, rqalpha.__version__)'

echo "[r3-post-ecs] 1/3 并行 server 单树 + Huayuan 9 个目标年分片"
TREE_PIDS=()
TREE_NAMES=()
"$PY" "$POST" fit-server --round r3 --target-years 2018-2026 \
  --n-jobs "$TREE_THREADS" > "$LOG/fit_server.log" 2>&1 &
TREE_PIDS+=("$!")
TREE_NAMES+=(fit_server)
for year in "${HUAYUAN_YEARS[@]}"; do
  "$PY" "$POST" fit-huayuan --round r3 --target-years "$year" \
    --n-jobs "$TREE_THREADS" > "$LOG/fit_huayuan_${year}.log" 2>&1 &
  TREE_PIDS+=("$!")
  TREE_NAMES+=("fit_huayuan_${year}")
done

set +e
TREE_FAILURES=()
for index in "${!TREE_PIDS[@]}"; do
  wait "${TREE_PIDS[$index]}"
  rc=$?
  printf '%s\n' "$rc" > "$LOG/${TREE_NAMES[$index]}.exitcode"
  if [[ "$rc" -ne 0 ]]; then
    TREE_FAILURES+=("${TREE_NAMES[$index]}=$rc")
  fi
done
set -e
if (( ${#TREE_FAILURES[@]} > 0 )); then
  echo "[r3-post-ecs] tree worker 失败: ${TREE_FAILURES[*]}" >&2
  exit 5
fi

echo "[r3-post-ecs] 2/3 Huayuan 五树等权（不再 zscore）"
"$PY" "$POST" aggregate-huayuan --round r3 --target-years 2018-2026 \
  2>&1 | tee "$LOG/aggregate_huayuan.log"

TREE_ROOT="$ROUND/results/source_tree_compare_v3_r2"
TREE_FORMAL_COUNT=0
for mode in server_single_tree huayuan_long_ensemble; do
  for candidate in combined weekly daily intraday; do
    [[ -s "$TREE_ROOT/$mode/$candidate/formal_score.parquet" ]] \
      && TREE_FORMAL_COUNT=$((TREE_FORMAL_COUNT + 1))
  done
done
[[ "$TREE_FORMAL_COUNT" == 8 ]] || {
  echo "[r3-post-ecs] 双树 formal 数 $TREE_FORMAL_COUNT != 8" >&2
  exit 6
}

echo "[r3-post-ecs] 3/3 inventory28/formal7/core40 native/fair 月周统一 P13 NET 回测"
BACKTEST_PROCESS_WORKERS=${AQH_R3_BACKTEST_PROCESS_WORKERS:-60}
BACKTEST_TASK_WORKERS=${AQH_R3_BACKTEST_TASK_WORKERS:-40}
BACKTEST_PRELOAD_PARENT=${AQH_R3_BACKTEST_PRELOAD_PARENT:-/dev/shm}
BACKTEST_RUNNING_TOTAL_OPTIMIZATION=${AQH_R3_BACKTEST_RUNNING_TOTAL_OPTIMIZATION:-0}
(( BACKTEST_PROCESS_WORKERS >= 1 && BACKTEST_PROCESS_WORKERS <= CPU_COUNT && BACKTEST_PROCESS_WORKERS <= 60 )) || {
  echo "[r3-post-ecs] BACKTEST_PROCESS_WORKERS 必须位于 [1, min($CPU_COUNT, 60)]" >&2
  exit 7
}
(( BACKTEST_TASK_WORKERS >= 1 && BACKTEST_TASK_WORKERS <= 40 )) || {
  echo "[r3-post-ecs] BACKTEST_TASK_WORKERS 必须位于 [1, 40]" >&2
  exit 7
}
BACKTEST_ARGS=(
  --stage all
  --skip-existing
  --matrix-root .data/matrix
  --max-workers "$BACKTEST_PROCESS_WORKERS"
  --task-workers "$BACKTEST_TASK_WORKERS"
  --preload-parent "$BACKTEST_PRELOAD_PARENT"
)
case "$BACKTEST_RUNNING_TOTAL_OPTIMIZATION" in
  0) ;;
  1) BACKTEST_ARGS+=(--use-running-total-optimization) ;;
  *)
    echo "[r3-post-ecs] AQH_R3_BACKTEST_RUNNING_TOTAL_OPTIMIZATION 只允许 0/1" >&2
    exit 7
    ;;
esac
echo "[r3-post-ecs] shared_rqalpha_workers=$BACKTEST_PROCESS_WORKERS outer_submit_threads=$BACKTEST_TASK_WORKERS (共享同一进程池，不相乘) preload_parent=$BACKTEST_PRELOAD_PARENT running_total_optimization=$BACKTEST_RUNNING_TOTAL_OPTIMIZATION arrow_threads=1"
OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 \
  MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  ARROW_NUM_THREADS=1 ARROW_IO_THREADS=1 \
  "$PY" "$BACKTEST" "${BACKTEST_ARGS[@]}" \
  2>&1 | tee "$LOG/backtest_all.log"

GATE_RESULT=$("$PY" - "$TREE_ROOT" <<'PY'
import json
import pathlib
import sys

import pandas as pd

root = pathlib.Path(sys.argv[1])
formal = (
    "stage1_weekly_ensemble",
    "stage1_daily_ensemble",
    "stage1_intraday_ensemble",
    "server_single_tree_combined",
    "huayuan_long_ensemble_combined",
    "v3",
    "r2_weekly",
)
fair_long = tuple(label for label in formal if label != "r2_weekly")
modes = ("monthly", "weekly")
view_labels = {
    "native": formal,
    "fair_all_candidates": formal,
    "fair_r3_v3_long": fair_long,
}
expected_tasks = {
    (view, mode, label)
    for view, labels in view_labels.items()
    for mode in modes
    for label in labels
}


def is_transient(parts):
    return any(
        part.startswith(".")
        or ".tmp-" in part
        or ".tmp." in part
        or ".backup-" in part
        for part in parts
    )


backtests_root = root / "backtests"
active_tasks = set()
for marker in backtests_root.rglob("_SUCCESS.json"):
    relative = marker.relative_to(backtests_root)
    if is_transient(relative.parts):
        continue
    if len(relative.parts) != 4:
        raise RuntimeError(f"invalid active marker layout: {relative}")
    view, mode, candidate, _filename = relative.parts
    coordinate = (view, mode, candidate)
    if coordinate in active_tasks:
        raise RuntimeError(f"duplicate active marker: {coordinate}")
    active_tasks.add(coordinate)
if active_tasks != expected_tasks:
    missing = sorted(expected_tasks - active_tasks)
    extra = sorted(active_tasks - expected_tasks)
    raise RuntimeError(
        f"active marker mismatch: count={len(active_tasks)} "
        f"missing={missing[:10]} extra={extra[:10]}"
    )

inventory = json.loads((root / "inventory.json").read_text(encoding="utf-8"))
inventory_labels = inventory.get("expected_labels")
inventory_rows = inventory.get("candidates")
if (
    not isinstance(inventory_labels, list)
    or len(inventory_labels) != 28
    or len(set(inventory_labels)) != 28
    or not isinstance(inventory_rows, list)
    or len(inventory_rows) != 28
    or {item.get("label") for item in inventory_rows if isinstance(item, dict)}
    != set(inventory_labels)
    or inventory.get("formal_backtest_labels") != list(formal)
    or inventory.get("status", {}).get("complete") is not True
):
    raise RuntimeError("inventory28/formal7 completion gate failed")

manifest_path = root / "backtest_manifest.json"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
if manifest.get("formal_backtest_labels") != list(formal):
    raise RuntimeError("backtest manifest formal labels do not match core7")
if manifest.get("expected_task_count") != 40:
    raise RuntimeError("backtest manifest expected_task_count != 40")
if manifest.get("expected_relative_pair_count") != 50:
    raise RuntimeError("backtest manifest expected_relative_pair_count != 50")
completed = manifest.get("completed_tasks")
if not isinstance(completed, list) or len(completed) != 40:
    raise RuntimeError(
        f"completed_tasks mismatch: {len(completed) if isinstance(completed, list) else None}"
    )
completed_tasks = {
    (item.get("view"), item.get("mode"), item.get("candidate"))
    for item in completed
    if isinstance(item, dict)
}
if len(completed_tasks) != 40 or completed_tasks != expected_tasks:
    raise RuntimeError("completed_tasks coordinates do not match core40")
policy = manifest.get("comparison_policy")
if not isinstance(policy, dict):
    raise RuntimeError("missing comparison_policy")
if policy.get("expected_task_count") != 40:
    raise RuntimeError("comparison_policy.expected_task_count != 40")
if policy.get("expected_relative_pair_count") != 50:
    raise RuntimeError("comparison_policy.expected_relative_pair_count != 50")

summary = pd.read_parquet(root / "summary.parquet")
if len(summary) != 40:
    raise RuntimeError(f"summary rows mismatch: {len(summary)}")

paired_ci = pd.read_parquet(root / "paired_daily_return_ci.parquet")
pair_columns = ["view", "mode", "candidate", "baseline"]
if any(column not in paired_ci.columns for column in pair_columns):
    raise RuntimeError("paired CI coordinate columns missing")
actual_pairs = set(map(tuple, paired_ci[pair_columns].itertuples(index=False, name=None)))
expected_pairs = set()
for view, labels in view_labels.items():
    for mode in modes:
        for baseline in ("v3", "r2_weekly"):
            if baseline not in labels:
                continue
            for candidate in labels:
                if candidate not in ("v3", "r2_weekly"):
                    expected_pairs.add((view, mode, candidate, baseline))
if len(paired_ci) != 50 or len(actual_pairs) != 50 or actual_pairs != expected_pairs:
    raise RuntimeError(
        f"paired CI mismatch: rows={len(paired_ci)} unique_pairs={len(actual_pairs)}"
    )

expected_benchmark_gates = {
    "fair_all_candidates/monthly": set(formal),
    "fair_all_candidates/weekly": set(formal),
    "fair_r3_v3_long/monthly": set(fair_long),
    "fair_r3_v3_long/weekly": set(fair_long),
}
benchmark_gates = manifest.get("benchmark_gates")
if not isinstance(benchmark_gates, dict) or set(benchmark_gates) != set(
    expected_benchmark_gates
):
    raise RuntimeError("benchmark gate keys do not match the four fair view/mode groups")
for key, expected_labels in expected_benchmark_gates.items():
    gate = benchmark_gates[key]
    if not isinstance(gate, dict):
        raise RuntimeError(f"invalid benchmark gate: {key}")
    actual_labels = set(gate.get("candidate_hashes", {}))
    declared_labels = set(gate.get("expected_candidates", []))
    if actual_labels != expected_labels or declared_labels != expected_labels:
        raise RuntimeError(
            f"benchmark gate candidate mismatch: {key} "
            f"actual={len(actual_labels)} declared={len(declared_labels)}"
        )
    if not gate.get("shared_benchmark_nav_sha256"):
        raise RuntimeError(f"benchmark gate missing shared hash: {key}")

print(
    json.dumps(
        {
            "active_success": len(active_tasks),
            "completed_tasks": len(completed),
            "summary_rows": len(summary),
            "paired_ci_unique_pairs": len(actual_pairs),
            "benchmark_gate_sizes": {
                key: len(labels) for key, labels in expected_benchmark_gates.items()
            },
        },
        sort_keys=True,
    )
)
PY
)
echo "[r3-post-ecs] completion_gate=$GATE_RESULT"
echo "[r3-post-ecs] PASS: 8 tree formal + inventory28/formal7/core40 backtest"
