#!/usr/bin/env bash
# 训练已完成后的 inference-only 恢复链；绝不进入 build-pack/smoke/train。
set -Eeuo pipefail

cd "$(dirname "$0")/../../../.."

EXP=factor/panyue/us_abcm_research/exploration
ROUND=factor/panyue/us_abcm_research/rounds/r2
RUN_STATE_DIR=${AQH_US_R2_RUN_STATE_DIR:?必须显式设置 AQH_US_R2_RUN_STATE_DIR}
LOG=${AQH_US_R2_LOG_DIR:?必须显式设置 AQH_US_R2_LOG_DIR}
RUNNER="$EXP/infer_runtime_compat.py"
VARIANT=us_abcm_r2_r3_aligned
TRAIN_YEARS=2019-2026
FORMAL_YEARS=2020-2026
PATCH_ID=serving_io_compat_v2
PREVIOUS_PATCH_ID=atomic_npz_path_collision_v1

if [[ -n "${PYTHONOPTIMIZE:-}" && "$PYTHONOPTIMIZE" != 0 ]]; then
  echo "[us-r2-infer] PYTHONOPTIMIZE 必须为空或 0" >&2
  exit 2
fi
if [[ -z "${PY_BIN:-}" ]]; then
  echo "[us-r2-infer] 必须显式设置 PY_BIN" >&2
  exit 2
fi
if [[ "$PY_BIN" = /* ]]; then
  PY="$PY_BIN"
else
  PY="$PWD/$PY_BIN"
fi
[[ -x "$PY" ]] || { echo "[us-r2-infer] PY_BIN 不可执行: $PY" >&2; exit 2; }
[[ -f "$RUNNER" ]] || { echo "[us-r2-infer] compatibility runner 缺失: $RUNNER" >&2; exit 2; }

PROJECT_REAL=$(readlink -f "$PWD" || true)
PY_PARENT=$(cd "$(dirname "$PY")" && pwd -P)
PY_PATH="$PY_PARENT/$(basename "$PY")"
case "$PROJECT_REAL" in
  /lakebase/panyue/*) ;;
  *) echo "[us-r2-infer] 项目必须位于个人 Lakebase: $PROJECT_REAL" >&2; exit 4 ;;
esac
case "$PY_PATH" in
  "$PROJECT_REAL"/.venv/*) ;;
  *) echo "[us-r2-infer] PY_BIN 必须位于当前项目 .venv: $PY_PATH" >&2; exit 4 ;;
esac

export AQH_COMPAT_DIR="$PWD/factor/panyue/us_abcm_research/cloud_deploy"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p "$RUN_STATE_DIR" "$LOG"

# 与正式 launcher 共用同一锁，杜绝训练/推理 master 重叠。
exec 9>"$ROUND/run_r2.lock"
flock -n 9 || { echo "[us-r2-infer] 已有 master 持锁，拒绝重复启动" >&2; exit 3; }

for path in \
  "$RUN_STATE_DIR/run_r2.pid" \
  "$RUN_STATE_DIR/run_r2.exitcode" \
  "$LOG/infer_gpu0.log" \
  "$LOG/infer_gpu0.exitcode"; do
  if [[ -f "$path" && ! -e "$path.before_${PATCH_ID}" ]]; then
    cp -p -- "$path" "$path.before_${PATCH_ID}"
  fi
done

printf '%s\n' "$$" > "$RUN_STATE_DIR/run_r2.pid.tmp"
mv "$RUN_STATE_DIR/run_r2.pid.tmp" "$RUN_STATE_DIR/run_r2.pid"
printf '255\n' > "$RUN_STATE_DIR/run_r2.exitcode.tmp"
mv "$RUN_STATE_DIR/run_r2.exitcode.tmp" "$RUN_STATE_DIR/run_r2.exitcode"
printf '255\n' > "$LOG/infer_gpu0.exitcode.tmp"
mv "$LOG/infer_gpu0.exitcode.tmp" "$LOG/infer_gpu0.exitcode"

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

on_signal() {
  echo "[us-r2-infer] master 收到终止信号" >&2
  exit 130
}

on_exit() {
  local rc=$?
  trap - EXIT INT TERM
  terminate_children
  printf '%s\n' "$rc" > "$RUN_STATE_DIR/run_r2.exitcode.tmp"
  mv "$RUN_STATE_DIR/run_r2.exitcode.tmp" "$RUN_STATE_DIR/run_r2.exitcode"
  exit "$rc"
}

trap on_signal INT TERM
trap on_exit EXIT

echo "[us-r2-infer] START pid=$$ patch=$PATCH_ID"

for worker in gpu0_worker0 gpu0_worker1 gpu1_worker0 gpu1_worker1; do
  marker="$LOG/${worker}.exitcode"
  [[ -f "$marker" && "$(tr -d '\r\n' < "$marker")" == 0 ]] || {
    echo "[us-r2-infer] worker gate 未通过: $marker" >&2
    exit 5
  }
done

CHECKPOINT_ROOT="$ROUND/checkpoints/stage1/$VARIANT"
checkpoint_count=$(find "$CHECKPOINT_ROOT" -type f -name 'seed_*.pt' ! -name '*.resume.pt' | wc -l | tr -d ' ')
resume_count=$(find "$CHECKPOINT_ROOT" -type f -name '*.resume.pt' | wc -l | tr -d ' ')
if [[ "$checkpoint_count" != 40 || "$resume_count" != 0 ]]; then
  echo "[us-r2-infer] checkpoint gate 失败: checkpoint=$checkpoint_count resume=$resume_count" >&2
  exit 5
fi

# 首次失败发生在 score 原子提交之后、weak NPZ 写入之前。只接受并保留这一个
# 精确 partial 状态；先做结构审计，再重命名为不匹配正式 glob 的失败证据。
SERVING_ROOT="$ROUND/results/stage1_serving/$VARIANT"
PARTIAL_SCORE="$SERVING_ROOT/2019/seed_990203_score.parquet"
PARTIAL_WEAK="$SERVING_ROOT/2019/seed_990203_weak.npz"
PARTIAL_META="$SERVING_ROOT/2019/seed_990203_meta.json"
PARTIAL_AUDIT="$SERVING_ROOT/2019/seed_990203_score.parquet.failed-${PATCH_ID}"
OBJECT_SCORE_AUDIT="$SERVING_ROOT/2019/seed_990203_score.parquet.failed-dates-object-v1"
OBJECT_WEAK_AUDIT="$SERVING_ROOT/2019/seed_990203_weak.npz.failed-dates-object-v1"
OBJECT_META_AUDIT="$SERVING_ROOT/2019/seed_990203_meta.json.failed-dates-object-v1"
if [[ -f "$PARTIAL_SCORE" && -f "$PARTIAL_WEAK" && -f "$PARTIAL_META" ]]; then
  if "$PY" - "$PARTIAL_SCORE" "$PARTIAL_WEAK" "$PARTIAL_META" "$PREVIOUS_PATCH_ID" <<'PY'
from pathlib import Path
import json
import sys

import numpy as np
import pandas as pd

score_path, weak_path, meta_path = map(Path, sys.argv[1:4])
expected_patch = sys.argv[4]
score = pd.read_parquet(score_path)
assert not score.empty and score.shape[1] > 0, score.shape
assert isinstance(score.index, pd.DatetimeIndex)
assert not score.index.has_duplicates and score.index.is_monotonic_increasing
assert set(int(year) for year in score.index.year) == {2019}
meta = json.loads(meta_path.read_text(encoding="utf-8"))
assert meta.get("runtime_patch") == expected_patch, meta.get("runtime_patch")
with np.load(weak_path, allow_pickle=False) as weak:
    assert str(weak["runtime_patch"].item()) == expected_patch
    assert weak["weak"].shape[:2] == score.shape
    try:
        weak["dates"]
    except ValueError as exc:
        assert "Object arrays cannot be loaded" in str(exc), str(exc)
    else:
        raise AssertionError("dates 并非预期的 object/pickle 失败状态")
print(
    "[us-r2-infer] object-dates triple audit PASS: "
    f"score={score.shape} patch={expected_patch}"
)
PY
  then
    for target in "$OBJECT_SCORE_AUDIT" "$OBJECT_WEAK_AUDIT" "$OBJECT_META_AUDIT"; do
      [[ ! -e "$target" ]] || {
        echo "[us-r2-infer] object-dates audit 目标已存在: $target" >&2
        exit 5
      }
    done
    sha256sum "$PARTIAL_SCORE" "$PARTIAL_WEAK" "$PARTIAL_META"
    mv "$PARTIAL_SCORE" "$OBJECT_SCORE_AUDIT"
    mv "$PARTIAL_WEAK" "$OBJECT_WEAK_AUDIT"
    mv "$PARTIAL_META" "$OBJECT_META_AUDIT"
    echo "[us-r2-infer] object-dates 三件套已改名保留审计"
  fi
fi
if [[ -f "$PARTIAL_SCORE" && ! -e "$PARTIAL_WEAK" && ! -e "$PARTIAL_META" ]]; then
  [[ ! -e "$PARTIAL_AUDIT" ]] || {
    echo "[us-r2-infer] partial audit 目标已存在: $PARTIAL_AUDIT" >&2
    exit 5
  }
  "$PY" - "$PARTIAL_SCORE" <<'PY'
from pathlib import Path
import sys

import pandas as pd

path = Path(sys.argv[1])
frame = pd.read_parquet(path)
assert not frame.empty and frame.shape[1] > 0, frame.shape
assert isinstance(frame.index, pd.DatetimeIndex), type(frame.index)
assert not frame.index.has_duplicates
assert frame.index.is_monotonic_increasing
assert set(int(year) for year in frame.index.year) == {2019}
print(
    "[us-r2-infer] partial score audit PASS: "
    f"shape={frame.shape} range={frame.index.min().date()}..{frame.index.max().date()}"
)
PY
  sha256sum "$PARTIAL_SCORE"
  mv "$PARTIAL_SCORE" "$PARTIAL_AUDIT"
  echo "[us-r2-infer] partial score 已保留为审计证据: $PARTIAL_AUDIT"
elif [[ -e "$PARTIAL_SCORE" || -e "$PARTIAL_WEAK" || -e "$PARTIAL_META" ]]; then
  # 三件套完整时由 infer 内部逐字段验证并 skip；其他 partial 形态一律拒绝。
  if [[ ! -f "$PARTIAL_SCORE" || ! -f "$PARTIAL_WEAK" || ! -f "$PARTIAL_META" ]]; then
    echo "[us-r2-infer] 发现非预期 serving partial 状态，拒绝运行" >&2
    exit 5
  fi
fi

echo "[us-r2-infer] 7/9 serving inference on GPU0"
CUDA_VISIBLE_DEVICES=0 "$PY" "$RUNNER" infer --path weekly --round r2 \
  --years "$TRAIN_YEARS" --device cuda:0 > "$LOG/infer_gpu0.log" 2>&1 &
IPID=$!
CHILD_PIDS=("$IPID")
set +e
wait "$IPID"
IRC=$?
set -e
CHILD_PIDS=()
printf '%s\n' "$IRC" > "$LOG/infer_gpu0.exitcode.tmp"
mv "$LOG/infer_gpu0.exitcode.tmp" "$LOG/infer_gpu0.exitcode"
if [[ "$IRC" -ne 0 ]]; then
  echo "[us-r2-infer] infer 失败: gpu0=$IRC" >&2
  exit 6
fi

echo "[us-r2-infer] 8/9 verify 80 serving files"
"$PY" "$RUNNER" verify-serving --path weekly --round r2 --years "$TRAIN_YEARS" \
  2>&1 | tee "$LOG/verify_serving_${VARIANT}.log"

echo "[us-r2-infer] 9/9 exact five-seed formal for 2020-2026"
"$PY" "$RUNNER" formal --path weekly --round r2 --years "$FORMAL_YEARS" \
  2>&1 | tee "$LOG/formal_${VARIANT}.log"

"$PY" - "$ROUND" "$VARIANT" <<'PY' 2>&1 | tee "$LOG/final_artifact_gate.log"
from __future__ import annotations

import json
from pathlib import Path
import sys

import pandas as pd

round_dir = Path(sys.argv[1])
variant = sys.argv[2]
internal_years = range(2019, 2027)
formal_years = range(2020, 2027)
seeds = (990203, 3407, 1729, 1447, 42)

checkpoint_stage_root = round_dir / "checkpoints" / "stage1"
checkpoint_root = checkpoint_stage_root / variant
variant_dirs = {path.name for path in checkpoint_stage_root.iterdir() if path.is_dir()}
if variant_dirs != {variant}:
    raise RuntimeError(
        f"checkpoint variant exact-set mismatch: {sorted(variant_dirs)} != {[variant]}"
    )
expected_checkpoints = {
    checkpoint_root / str(year) / f"seed_{seed}.pt"
    for year in internal_years
    for seed in seeds
}
actual_checkpoints = set(checkpoint_root.glob("*/*.pt"))

serving_stage_root = round_dir / "results" / "stage1_serving"
serving_root = serving_stage_root / variant
serving_variant_dirs = {
    path.name for path in serving_stage_root.iterdir() if path.is_dir()
}
if serving_variant_dirs != {variant}:
    raise RuntimeError(
        f"serving variant exact-set mismatch: {sorted(serving_variant_dirs)} != {[variant]}"
    )
expected_serving = {
    path
    for year in internal_years
    for seed in seeds
    for path in (
        serving_root / str(year) / f"seed_{seed}_score.parquet",
        serving_root / str(year) / f"seed_{seed}_weak.npz",
    )
}
actual_serving = set(serving_root.glob("*/*_score.parquet"))
actual_serving.update(serving_root.glob("*/*_weak.npz"))

formal_path = round_dir / "results" / "formal_factor.parquet"
formal_meta_path = round_dir / "results" / "formal_factor.meta.json"
expected_formals = {formal_path}
actual_formals = set((round_dir / "results").glob("formal_factor*.parquet"))


def require_exact(label: str, actual: set[Path], expected: set[Path]) -> None:
    missing = sorted(str(path) for path in expected - actual)
    unexpected = sorted(str(path) for path in actual - expected)
    if missing or unexpected:
        raise RuntimeError(
            f"{label} exact-set mismatch: missing={missing[:10]}, "
            f"unexpected={unexpected[:10]}"
        )


require_exact("checkpoints", actual_checkpoints, expected_checkpoints)
require_exact("serving", actual_serving, expected_serving)
require_exact("formal", actual_formals, expected_formals)
counts = (len(actual_checkpoints), len(actual_serving), len(actual_formals))
if counts != (40, 80, 1):
    raise RuntimeError(f"artifact counts mismatch: {counts} != (40, 80, 1)")

resume_files = sorted(checkpoint_root.rglob("*.resume.pt"))
temp_files = sorted(
    path for path in round_dir.rglob("*") if path.is_file() and ".tmp" in path.name
)
if resume_files:
    raise RuntimeError(
        f"formal checkpoint tree contains resume files: "
        f"{[str(path) for path in resume_files[:10]]}"
    )
if temp_files:
    raise RuntimeError(
        f"round tree contains temporary files: {[str(path) for path in temp_files[:10]]}"
    )

if not formal_meta_path.is_file():
    raise RuntimeError(f"formal identity meta missing: {formal_meta_path}")
meta = json.loads(formal_meta_path.read_text(encoding="utf-8"))
if not isinstance(meta, dict):
    raise RuntimeError(f"formal identity meta is not an object: {formal_meta_path}")
if meta.get("variant") != variant:
    raise RuntimeError(f"formal variant mismatch: {meta.get('variant')!r} != {variant!r}")
if meta.get("runtime_patch") != "serving_io_compat_v2":
    raise RuntimeError(f"formal runtime patch missing/mismatch: {meta.get('runtime_patch')!r}")
if not isinstance(meta.get("runtime_code_sha256"), dict):
    raise RuntimeError("formal runtime_code_sha256 missing")
if not isinstance(meta.get("runtime_patch_sha256"), str):
    raise RuntimeError("formal runtime_patch_sha256 missing")

frame = pd.read_parquet(formal_path)
if frame.empty or frame.shape[1] == 0:
    raise RuntimeError(f"formal parquet is empty: {formal_path} shape={frame.shape}")
if not isinstance(frame.index, pd.DatetimeIndex):
    raise RuntimeError(f"formal index is not DatetimeIndex: {formal_path}")
if frame.index.has_duplicates:
    raise RuntimeError(f"formal parquet has duplicate index: {formal_path}")
if not frame.index.is_monotonic_increasing:
    raise RuntimeError(f"formal parquet index is not monotonic: {formal_path}")
present_years = sorted(set(int(year) for year in frame.index.year))
expected_years = list(formal_years)
if present_years != expected_years:
    raise RuntimeError(f"formal publication years mismatch: {present_years} != {expected_years}")
if frame.index.min() < pd.Timestamp("2020-01-01"):
    raise RuntimeError(f"formal contains pre-2020 rows: first={frame.index.min()}")

print(
    "[us-r2] final artifact gate PASS: "
    f"checkpoints={counts[0]} serving={counts[1]} formal={counts[2]} "
    f"shape={frame.shape} range={frame.index.min().date()}..{frame.index.max().date()}"
)
PY

echo "[us-r2-infer] COMPLETE: 40 checkpoints + 80 serving files + 1 formal parquet"
