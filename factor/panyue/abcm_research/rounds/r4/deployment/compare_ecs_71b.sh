#!/usr/bin/env bash
# SPEC §7.1B: R4 daily/intraday 头宽消融 + Stage-2 两树回测 + weekly 06-01 重切。
# 全部实验截止 2026-06-01; R3 侧只读复用 native 已完成回测; short 树 R4-only。
set -euo pipefail

usage() {
  echo "usage: compare_ecs_71b.sh <daily|intraday|long|short|weekly-recut>" >&2
  exit 2
}
[[ $# -eq 1 ]] || usage
EXPERIMENT=$1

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
R3_BASELINE_RESULTS="$R3/results/source_tree_compare_v3_r2"
HORIZON_END=2026-06-01
LOG="$R4/logs/compare_ecs_71b"
mkdir -p "$LOG"

case "$EXPERIMENT" in
  daily)
    R4_SCORE="$R4/results/stage1_formal/formal_daily_r4_alpha8_risk8_factor.parquet"
    R3_SCORE="$R3/results/stage2_tree_subset/formal_daily_r3_faithful_factor.parquet"
    CANDIDATE_LABEL=r4_daily_8x8
    CANDIDATE_VARIANT=daily_r4_alpha8_risk8
    BASELINE_LABEL=r3_daily_16x16
    BASELINE_VARIANT=daily_r3_faithful
    BASELINE_SOURCE_LABEL=stage1_daily_ensemble
    VIEW=fair_r4_r3
    OUTPUT="$R4/results/daily_r3_reuse_comparison"
    EXPECTED=(2 2 4 2)
    LINEAGE_PATH=daily
    ;;
  intraday)
    R4_SCORE="$R4/results/stage1_formal/formal_intraday30m_r4_alpha8_risk8_factor.parquet"
    R3_SCORE="$R3/results/stage2_tree_subset/formal_intraday30m_r3_faithful_factor.parquet"
    CANDIDATE_LABEL=r4_intraday_8x8
    CANDIDATE_VARIANT=intraday30m_r4_alpha8_risk8
    BASELINE_LABEL=r3_intraday_16x16
    BASELINE_VARIANT=intraday30m_r3_faithful
    BASELINE_SOURCE_LABEL=stage1_intraday_ensemble
    VIEW=fair_r4_r3
    OUTPUT="$R4/results/intraday_r3_reuse_comparison"
    EXPECTED=(2 2 4 2)
    LINEAGE_PATH=intraday
    ;;
  weekly-recut)
    R4_SCORE="$R4/results/stage1_formal/formal_weekly_r4_alpha8_risk8_factor.parquet"
    R3_SCORE="$R3/results/stage2_tree_subset/formal_weekly_r3_server_aligned_factor.parquet"
    CANDIDATE_LABEL=r4_weekly_8x8
    CANDIDATE_VARIANT=weekly_r4_alpha8_risk8
    BASELINE_LABEL=r3_weekly_16x16
    BASELINE_VARIANT=weekly_r3_server_aligned
    BASELINE_SOURCE_LABEL=stage1_weekly_ensemble
    VIEW=fair_r4_r3
    OUTPUT="$R4/results/weekly_r3_reuse_comparison_2026h1"
    EXPECTED=(2 2 4 2)
    LINEAGE_PATH=weekly
    ;;
  long)
    R4_SCORE="$R4/results/stage2_huayuan/huayuan_long_ensemble/combined/formal_score.parquet"
    R3_SCORE="$R3_BASELINE_RESULTS/huayuan_long_ensemble/combined/formal_score.parquet"
    CANDIDATE_LABEL=r4_huayuan_long_8x8
    CANDIDATE_VARIANT=huayuan_long_ensemble
    BASELINE_LABEL=r3_huayuan_long_16x16
    BASELINE_VARIANT=huayuan_long_ensemble
    BASELINE_SOURCE_LABEL=huayuan_long_ensemble_combined
    VIEW=fair_r4_r3
    OUTPUT="$R4/results/stage2_tree_comparison/long"
    EXPECTED=(2 2 4 2)
    LINEAGE_PATH=
    ;;
  short)
    R4_SCORE="$R4/results/stage2_huayuan/huayuan_short_ensemble/combined/formal_score.parquet"
    R3_SCORE=
    CANDIDATE_LABEL=r4_huayuan_short_8x8
    CANDIDATE_VARIANT=huayuan_short_ensemble
    BASELINE_LABEL=
    BASELINE_VARIANT=
    BASELINE_SOURCE_LABEL=
    VIEW=native_r4_only
    OUTPUT="$R4/results/stage2_tree_comparison/short"
    EXPECTED=(2 0 2 0)
    LINEAGE_PATH=
    ;;
  *)
    usage
    ;;
esac

export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"

command -v flock >/dev/null || { echo "[r4-compare-71b] 缺 flock" >&2; exit 2; }
exec 9>"$R4/run_r4_compare_71b_ecs.lock"
flock -n 9 || { echo "[r4-compare-71b] 已有 §7.1B compare 持锁" >&2; exit 3; }

echo "$$" > "$R4/run_r4_compare_71b_ecs.pid.tmp"
mv "$R4/run_r4_compare_71b_ecs.pid.tmp" "$R4/run_r4_compare_71b_ecs.pid"
echo 255 > "$R4/run_r4_compare_71b_ecs.exitcode.tmp"
mv "$R4/run_r4_compare_71b_ecs.exitcode.tmp" "$R4/run_r4_compare_71b_ecs.exitcode"
on_exit() {
  local rc=$?
  echo "$rc" > "$R4/run_r4_compare_71b_ecs.exitcode.tmp"
  mv "$R4/run_r4_compare_71b_ecs.exitcode.tmp" "$R4/run_r4_compare_71b_ecs.exitcode"
}
trap on_exit EXIT

EXPECTED_PROJECT_DATA_ROOT=${AQH_EXPECTED_PROJECT_DATA_ROOT:-/lakebase/panyue/aqh-data}
EXPECTED_RAW_ROOT=${AQH_EXPECTED_RAW_ROOT:-/lakebase/data/raw}
[[ -L .data ]] || { echo "[r4-compare-71b] .data 必须是个人 overlay 软链接" >&2; exit 4; }
ACTUAL_PROJECT_DATA_ROOT=$(readlink -f .data)
EXPECTED_PROJECT_DATA_ROOT=$(readlink -f "$EXPECTED_PROJECT_DATA_ROOT")
ACTUAL_RAW_ROOT=$(readlink -f .data/raw)
EXPECTED_RAW_ROOT=$(readlink -f "$EXPECTED_RAW_ROOT")
[[ "$ACTUAL_PROJECT_DATA_ROOT" == "$EXPECTED_PROJECT_DATA_ROOT" ]] || {
  echo "[r4-compare-71b] .data 身份不符: $ACTUAL_PROJECT_DATA_ROOT != $EXPECTED_PROJECT_DATA_ROOT" >&2
  exit 4
}
[[ -L .data/raw && "$ACTUAL_RAW_ROOT" == "$EXPECTED_RAW_ROOT" ]] || {
  echo "[r4-compare-71b] raw 公共链接不符: $ACTUAL_RAW_ROOT != $EXPECTED_RAW_ROOT" >&2
  exit 4
}

# 本轮 (r4 daily/intraday 扩容) 的真实 master 落点: H20 + RTX5000 训练与 H20 后处理;
# stage1 产物级权威由下方 stage2_gate.json v3 PASS 承担 (counts 150/300/3, resume=0)。
for master_exitcode in \
  "$R4/run_r4_daily_intraday_h20.exitcode" \
  "$R4/run_r4_daily_intraday_rtx5000.exitcode" \
  "$R4/run_r4_postprocess_h20.exitcode"; do
  [[ "$(cat "$master_exitcode" 2>/dev/null || true)" == 0 ]] || {
    echo "[r4-compare-71b] R4 master 未以 0 完成: $master_exitcode" >&2
    exit 4
  }
done
# stage2_gate.json 是 §7.1B 全部实验的产物权威: v3 契约 (2026 水平截断 06-01 +
# 跨设备 serving 分档) 覆盖 stage1 三路、consolidation 与两树全部正式产物。
"$PY" - "$R4/results/stage2_gate.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    report = json.load(handle)
if report.get("status") != "PASS" or report.get("schema") != "aqh.abcm.r4.stage2_gate.v3":
    raise SystemExit("[r4-compare-71b] R4 stage2 gate v3 未 PASS, 拒绝回测")
print("[r4-compare-71b] stage2 gate v3 PASS 确认")
PY
[[ -s "$R4_SCORE" ]] || { echo "[r4-compare-71b] 缺 R4 formal: $R4_SCORE" >&2; exit 4; }
if [[ -n "$R3_SCORE" ]]; then
  [[ -s "$R3_SCORE" ]] || { echo "[r4-compare-71b] 缺 R3 formal: $R3_SCORE" >&2; exit 4; }
  [[ -s "$R3_BASELINE_RESULTS/backtest_manifest.json" ]] || {
    echo "[r4-compare-71b] 缺 R3 已完成回测 manifest: $R3_BASELINE_RESULTS" >&2
    exit 4
  }
fi
if find "$R4/checkpoints" -type f -name '*.resume.pt' -print -quit | grep -q .; then
  echo "[r4-compare-71b] R4 仍有 resume，拒绝回测" >&2
  exit 4
fi

# stage1 实验独立复核 R4 该路精确产物集合 (只加载首尾 sentinel, 不重读大产物);
# tree 实验的完整血缘已由 stage2 gate v3 验证, 不在启动前重复。
if [[ -n "$LINEAGE_PATH" ]]; then
"$PY" - "$R4" "$R4_SCORE" "$LINEAGE_PATH" <<'PY'
from pathlib import Path
import sys

import numpy as np
import torch

from factor.panyue.abcm_research.exploration.backtest_pairwise import (
    validate_abcm_checkpoint_head_dimensions,
)

seeds = (990203, 3407, 1729, 1447, 42)
years = tuple(range(2017, 2027))
variants = {
    "weekly": "weekly_r4_alpha8_risk8",
    "daily": "daily_r4_alpha8_risk8",
    "intraday": "intraday30m_r4_alpha8_risk8",
}


def require_exact(label: str, actual: set[Path], expected: set[Path]) -> None:
    missing = sorted(str(path) for path in expected - actual)
    unexpected = sorted(str(path) for path in actual - expected)
    if missing or unexpected:
        raise RuntimeError(
            f"{label} exact-set mismatch: missing={missing[:10]}, "
            f"unexpected={unexpected[:10]}"
        )


def verify_r4_path_lineage(round_dir: Path, formal_path: Path, path: str) -> None:
    variant = variants[path]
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
        item
        for year in years
        for seed in seeds
        for item in (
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
    for checkpoint in checkpoint_sentinels:
        payload = torch.load(checkpoint, map_location="cpu", weights_only=False)
        manifest = payload.get("manifest", {})
        identity = (
            manifest.get("path"),
            manifest.get("variant"),
            int(manifest.get("model_year", -1)),
            int(manifest.get("seed", -1)),
        )
        expected_identity = (
            path,
            variant,
            int(checkpoint.parent.name),
            int(checkpoint.stem.removeprefix("seed_")),
        )
        if identity != expected_identity:
            raise RuntimeError(
                f"checkpoint lineage mismatch: {checkpoint}; "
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
    for weak_path in weak_sentinels:
        with np.load(weak_path, allow_pickle=False) as weak:
            dims = (int(weak["alpha_dim"].item()), int(weak["risk_dim"].item()))
            if dims != (alpha_dim, risk_dim) or weak["weak"].shape[-1] != alpha_dim + risk_dim:
                raise RuntimeError(f"serving lineage mismatch: {weak_path}; dims={dims}")

    if not formal_path.is_file() or formal_path.stat().st_size == 0:
        raise RuntimeError(f"formal missing or empty: {formal_path}")
    formal_root = round_dir / "results" / "stage1_formal"
    actual_formals = set(formal_root.glob("formal_*.parquet"))
    expected_formals = {
        formal_root / f"formal_{name}_factor.parquet" for name in variants.values()
    }
    require_exact("r4 formal", actual_formals, expected_formals)


r4, r4_score, path = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
verify_r4_path_lineage(Path(r4), r4_score, path)
print(f"[r4-compare-71b] R4 lineage PASS ({path}): exact 50 checkpoint / 100 serving / 3 formal; sentinel heads=8/8")
PY
fi

CPU_COUNT=$(getconf _NPROCESSORS_ONLN)
PROCESS_WORKERS=20
TASK_WORKERS=2
PRELOAD_PARENT=${AQH_R4_COMPARE_PRELOAD_PARENT:-/dev/shm}
RUNNING_TOTAL_OPTIMIZATION=${AQH_R4_COMPARE_RUNNING_TOTAL_OPTIMIZATION:-0}
(( CPU_COUNT >= PROCESS_WORKERS )) || {
  echo "[r4-compare-71b] ECS CPU 不足：要求固定 20 个共享 RQAlpha worker，实际 $CPU_COUNT" >&2
  exit 4
}

ARGS=(
  --candidate-label "$CANDIDATE_LABEL"
  --candidate-score "$R4_SCORE"
  --candidate-variant "$CANDIDATE_VARIANT"
  --candidate-alpha-dim 8
  --candidate-risk-dim 8
  --output-root "$OUTPUT"
  --matrix-root .data/matrix
  --view "$VIEW"
  --modes monthly,weekly
  --required-years 2018-2026
  --end "$HORIZON_END"
  --max-workers "$PROCESS_WORKERS"
  --task-workers "$TASK_WORKERS"
  --preload-parent "$PRELOAD_PARENT"
  --skip-existing
  --expected-executed-task-count "${EXPECTED[0]}"
  --expected-reused-baseline-task-count "${EXPECTED[1]}"
  --expected-comparison-input-count "${EXPECTED[2]}"
  --expected-relative-pair-count "${EXPECTED[3]}"
)
if [[ -n "$BASELINE_LABEL" ]]; then
  ARGS+=(
    --baseline-label "$BASELINE_LABEL"
    --baseline-score "$R3_SCORE"
    --baseline-variant "$BASELINE_VARIANT"
    --baseline-alpha-dim 16
    --baseline-risk-dim 16
    --baseline-results-root "$R3_BASELINE_RESULTS"
    --baseline-source-label "$BASELINE_SOURCE_LABEL"
    --baseline-source-view native
    --require-identical-axis-mask
  )
else
  ARGS+=(--no-baseline)
fi
case "$RUNNING_TOTAL_OPTIMIZATION" in
  0) ;;
  1) ARGS+=(--use-running-total-optimization) ;;
  *)
    echo "[r4-compare-71b] AQH_R4_COMPARE_RUNNING_TOTAL_OPTIMIZATION 只允许 0/1" >&2
    exit 4
    ;;
esac

echo "[r4-compare-71b] experiment=$EXPERIMENT python=$PY cpu=$CPU_COUNT shared_workers=$PROCESS_WORKERS task_threads=$TASK_WORKERS preload=$PRELOAD_PARENT end=$HORIZON_END"
"$PY" -c 'import numpy, pandas, pyarrow, rqalpha, torch; print("runtime", numpy.__version__, pandas.__version__, pyarrow.__version__, rqalpha.__version__, torch.__version__)'

OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 \
  MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  ARROW_NUM_THREADS=1 ARROW_IO_THREADS=1 \
  "$PY" "$DRIVER" "${ARGS[@]}" \
  2>&1 | tee "$LOG/backtest_pairwise_$EXPERIMENT.log"

OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 \
  MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  ARROW_NUM_THREADS=1 ARROW_IO_THREADS=1 \
  "$PY" "$DRIVER" "${ARGS[@]}" --validate-only \
  2>&1 | tee "$LOG/validate_pairwise_$EXPERIMENT.log"

echo "[r4-compare-71b] PASS ($EXPERIMENT): executed R4=${EXPECTED[0]}, reused R3=${EXPECTED[1]}, comparison inputs=${EXPECTED[2]}, relative pairs=${EXPECTED[3]}, end=$HORIZON_END"
