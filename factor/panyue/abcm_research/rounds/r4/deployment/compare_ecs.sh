#!/usr/bin/env bash
# R4-only Stage-1 Weekly 8/8 backtest with read-only R3 Weekly 16/16 reuse.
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

DRIVER=factor/panyue/abcm_research/exploration/backtest_pairwise.py
R4=factor/panyue/abcm_research/rounds/r4
R3=factor/panyue/abcm_research/rounds/r3
R4_SCORE="$R4/results/stage1_formal/formal_weekly_r4_alpha8_risk8_factor.parquet"
R3_SCORE="$R3/results/stage2_tree_subset/formal_weekly_r3_server_aligned_factor.parquet"
R3_BASELINE_RESULTS="$R3/results/source_tree_compare_v3_r2"
OUTPUT="$R4/results/weekly_r3_reuse_comparison"
LOG="$R4/logs/compare_ecs_reuse"
mkdir -p "$LOG"

export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"

command -v flock >/dev/null || { echo "[r4-compare] 缺 flock" >&2; exit 2; }
exec 9>"$R4/run_r4_compare_reuse_ecs.lock"
flock -n 9 || { echo "[r4-compare] 已有 ECS compare master 持锁" >&2; exit 3; }

echo "$$" > "$R4/run_r4_compare_reuse_ecs.pid.tmp"
mv "$R4/run_r4_compare_reuse_ecs.pid.tmp" "$R4/run_r4_compare_reuse_ecs.pid"
echo 255 > "$R4/run_r4_compare_reuse_ecs.exitcode.tmp"
mv "$R4/run_r4_compare_reuse_ecs.exitcode.tmp" "$R4/run_r4_compare_reuse_ecs.exitcode"
on_exit() {
  local rc=$?
  echo "$rc" > "$R4/run_r4_compare_reuse_ecs.exitcode.tmp"
  mv "$R4/run_r4_compare_reuse_ecs.exitcode.tmp" "$R4/run_r4_compare_reuse_ecs.exitcode"
}
trap on_exit EXIT

EXPECTED_PROJECT_DATA_ROOT=${AQH_EXPECTED_PROJECT_DATA_ROOT:-/lakebase/panyue/aqh-data}
EXPECTED_RAW_ROOT=${AQH_EXPECTED_RAW_ROOT:-/lakebase/data/raw}
[[ -L .data ]] || { echo "[r4-compare] .data 必须是个人 overlay 软链接" >&2; exit 4; }
ACTUAL_PROJECT_DATA_ROOT=$(readlink -f .data)
EXPECTED_PROJECT_DATA_ROOT=$(readlink -f "$EXPECTED_PROJECT_DATA_ROOT")
ACTUAL_RAW_ROOT=$(readlink -f .data/raw)
EXPECTED_RAW_ROOT=$(readlink -f "$EXPECTED_RAW_ROOT")
[[ "$ACTUAL_PROJECT_DATA_ROOT" == "$EXPECTED_PROJECT_DATA_ROOT" ]] || {
  echo "[r4-compare] .data 身份不符: $ACTUAL_PROJECT_DATA_ROOT != $EXPECTED_PROJECT_DATA_ROOT" >&2
  exit 4
}
[[ -L .data/raw && "$ACTUAL_RAW_ROOT" == "$EXPECTED_RAW_ROOT" ]] || {
  echo "[r4-compare] raw 公共链接不符: $ACTUAL_RAW_ROOT != $EXPECTED_RAW_ROOT" >&2
  exit 4
}

[[ "$(cat "$R4/run_r4.exitcode" 2>/dev/null || true)" == 0 ]] || {
  echo "[r4-compare] R4 GPU master 尚未以 0 完成" >&2
  exit 4
}
grep -Fq "final artifact gate PASS" "$R4/logs/final_artifact_gate.log" || {
  echo "[r4-compare] R4 final artifact gate 未通过" >&2
  exit 4
}
[[ -s "$R4_SCORE" ]] || { echo "[r4-compare] 缺 R4 formal: $R4_SCORE" >&2; exit 4; }
[[ -s "$R3_SCORE" ]] || { echo "[r4-compare] 缺 R3 formal: $R3_SCORE" >&2; exit 4; }
[[ -s "$R3_BASELINE_RESULTS/backtest_manifest.json" ]] || {
  echo "[r4-compare] 缺 R3 已完成回测 manifest: $R3_BASELINE_RESULTS" >&2
  exit 4
}
if find "$R4/checkpoints" -type f -name '*.resume.pt' -print -quit | grep -q .; then
  echo "[r4-compare] R4 仍有 resume，拒绝回测" >&2
  exit 4
fi
if find "$R4/results" -maxdepth 1 -type d -name 'stage2*' -print -quit | grep -q .; then
  echo "[r4-compare] R4 出现禁止的 Stage-2 目录" >&2
  exit 4
fi
for worker in gpu0_worker0 gpu0_worker1 gpu1_worker0 gpu1_worker1; do
  [[ "$(cat "$R4/logs/$worker.exitcode" 2>/dev/null || true)" == 0 ]] || {
    echo "[r4-compare] R4 worker 未以 0 完成: $worker" >&2
    exit 4
  }
done

# 不只信任 master/log 文本：ECS 独立复核 R4 Weekly 的精确产物集合，
# 但只加载首尾两个 checkpoint/serving sentinel，避免在回测启动前重读
# 100 份大训练产物。R3 的 score、mask、P13 与结果身份由 driver 逐项只读门禁。
"$PY" - "$R4" "$R4_SCORE" <<'PY'
from pathlib import Path
import sys

import numpy as np
import torch

from factor.panyue.abcm_research.exploration.backtest_pairwise import (
    validate_abcm_checkpoint_head_dimensions,
)

seeds = (990203, 3407, 1729, 1447, 42)
years = tuple(range(2017, 2027))


def require_exact(label: str, actual: set[Path], expected: set[Path]) -> None:
    missing = sorted(str(path) for path in expected - actual)
    unexpected = sorted(str(path) for path in actual - expected)
    if missing or unexpected:
        raise RuntimeError(
            f"{label} exact-set mismatch: missing={missing[:10]}, "
            f"unexpected={unexpected[:10]}"
        )


def verify_r4_weekly_lineage(round_dir: Path, formal_path: Path) -> None:
    variant = "weekly_r4_alpha8_risk8"
    alpha_dim = risk_dim = 8
    checkpoint_root = round_dir / "checkpoints" / "stage1" / variant
    expected_checkpoints = {
        checkpoint_root / str(year) / f"seed_{seed}.pt"
        for year in years
        for seed in seeds
    }
    actual_checkpoints = set(checkpoint_root.glob("*/seed_*.pt"))
    require_exact(f"{round_dir.name}/{variant} checkpoints", actual_checkpoints, expected_checkpoints)

    serving_root = round_dir / "results" / "stage1_serving" / variant
    expected_serving = {
        path
        for year in years
        for seed in seeds
        for path in (
            serving_root / str(year) / f"seed_{seed}_score.parquet",
            serving_root / str(year) / f"seed_{seed}_weak.npz",
        )
    }
    actual_serving = set(serving_root.glob("*/seed_*_score.parquet"))
    actual_serving.update(serving_root.glob("*/seed_*_weak.npz"))
    require_exact(f"{round_dir.name}/{variant} serving", actual_serving, expected_serving)

    checkpoint_sentinels = (
        checkpoint_root / str(years[0]) / f"seed_{seeds[0]}.pt",
        checkpoint_root / str(years[-1]) / f"seed_{seeds[-1]}.pt",
    )
    for path in checkpoint_sentinels:
        payload = torch.load(path, map_location="cpu", weights_only=False)
        manifest = payload.get("manifest", {})
        identity = (
            manifest.get("path"),
            manifest.get("variant"),
            int(manifest.get("model_year", -1)),
            int(manifest.get("seed", -1)),
        )
        expected_identity = (
            "weekly",
            variant,
            int(path.parent.name),
            int(path.stem.removeprefix("seed_")),
        )
        if identity != expected_identity:
            raise RuntimeError(
                f"checkpoint lineage mismatch: {path}; "
                f"identity={identity}, expected={expected_identity}"
            )
        validate_abcm_checkpoint_head_dimensions(
            payload,
            expected=(alpha_dim, risk_dim),
            require_manifest_dimensions=True,
        )

    weak_sentinels = (
        serving_root / str(years[0]) / f"seed_{seeds[0]}_weak.npz",
        serving_root / str(years[-1]) / f"seed_{seeds[-1]}_weak.npz",
    )
    for path in weak_sentinels:
        with np.load(path, allow_pickle=False) as weak:
            dims = (int(weak["alpha_dim"].item()), int(weak["risk_dim"].item()))
            if dims != (alpha_dim, risk_dim) or weak["weak"].shape[-1] != alpha_dim + risk_dim:
                raise RuntimeError(f"serving lineage mismatch: {path}; dims={dims}")

    if not formal_path.is_file() or formal_path.stat().st_size == 0:
        raise RuntimeError(f"formal missing or empty: {formal_path}")
    formal_root = round_dir / "results" / "stage1_formal"
    actual_formals = set(formal_root.glob("formal_*.parquet"))
    require_exact("r4 formal", actual_formals, {formal_path})


r4, r4_score = map(Path, sys.argv[1:])
verify_r4_weekly_lineage(r4, r4_score)
print("[r4-compare] R4 lineage PASS: exact 50 checkpoint / 100 serving / 1 formal; sentinel heads=8/8")
PY

CPU_COUNT=$(getconf _NPROCESSORS_ONLN)
PROCESS_WORKERS=20
TASK_WORKERS=2
PRELOAD_PARENT=${AQH_R4_COMPARE_PRELOAD_PARENT:-/dev/shm}
RUNNING_TOTAL_OPTIMIZATION=${AQH_R4_COMPARE_RUNNING_TOTAL_OPTIMIZATION:-0}
(( CPU_COUNT >= PROCESS_WORKERS )) || {
  echo "[r4-compare] ECS CPU 不足：要求固定 20 个共享 RQAlpha worker，实际 $CPU_COUNT" >&2
  exit 4
}

ARGS=(
  --candidate-label r4_weekly_8x8
  --candidate-score "$R4_SCORE"
  --candidate-variant weekly_r4_alpha8_risk8
  --candidate-alpha-dim 8
  --candidate-risk-dim 8
  --baseline-label r3_weekly_16x16
  --baseline-score "$R3_SCORE"
  --baseline-variant weekly_r3_server_aligned
  --baseline-alpha-dim 16
  --baseline-risk-dim 16
  --baseline-results-root "$R3_BASELINE_RESULTS"
  --baseline-source-label stage1_weekly_ensemble
  --baseline-source-view native
  --output-root "$OUTPUT"
  --matrix-root .data/matrix
  --view fair_r4_r3
  --modes monthly,weekly
  --required-years 2018-2026
  --require-identical-axis-mask
  --max-workers "$PROCESS_WORKERS"
  --task-workers "$TASK_WORKERS"
  --preload-parent "$PRELOAD_PARENT"
  --skip-existing
  --expected-executed-task-count 2
  --expected-reused-baseline-task-count 2
  --expected-comparison-input-count 4
  --expected-relative-pair-count 2
)
case "$RUNNING_TOTAL_OPTIMIZATION" in
  0) ;;
  1) ARGS+=(--use-running-total-optimization) ;;
  *)
    echo "[r4-compare] AQH_R4_COMPARE_RUNNING_TOTAL_OPTIMIZATION 只允许 0/1" >&2
    exit 4
    ;;
esac

echo "[r4-compare] python=$PY cpu=$CPU_COUNT shared_workers=$PROCESS_WORKERS task_threads=$TASK_WORKERS preload=$PRELOAD_PARENT"
"$PY" -c 'import numpy, pandas, pyarrow, rqalpha, torch; print("runtime", numpy.__version__, pandas.__version__, pyarrow.__version__, rqalpha.__version__, torch.__version__)'

OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 \
  MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  ARROW_NUM_THREADS=1 ARROW_IO_THREADS=1 \
  "$PY" "$DRIVER" "${ARGS[@]}" \
  2>&1 | tee "$LOG/backtest_pairwise.log"

OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 \
  MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  ARROW_NUM_THREADS=1 ARROW_IO_THREADS=1 \
  "$PY" "$DRIVER" "${ARGS[@]}" --validate-only \
  2>&1 | tee "$LOG/validate_pairwise.log"

echo "[r4-compare] PASS: executed R4=2, reused R3=2, comparison inputs=4, relative pairs=2"
