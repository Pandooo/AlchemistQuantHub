#!/usr/bin/env bash
# US ABCM r2: weekly-equivalent × 5 seed 年链，显式分配到 2×H20。
set -euo pipefail

cd "$(dirname "$0")/../../../.."

EXP=factor/panyue/us_abcm_research/exploration
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
ROUND=factor/panyue/us_abcm_research/rounds/r2
RUN_STATE_DIR=${AQH_US_R2_RUN_STATE_DIR:-$ROUND}
LOG=${AQH_US_R2_LOG_DIR:-$RUN_STATE_DIR/logs}
TRAINER="$EXP/train_r1.py"
DQ_VALIDATOR="$CLOUD/validate_required_matrices.py"
REFILTER_VALIDATOR="$CLOUD/validate_us_fmp_refilter_audit.py"
REFILTER_MANIFEST=${US_ACS_REFILTER_MANIFEST:-.data/raw/fmp/_audit/us_acs_common_filter/us_acs_refilter_20260714T020338Z/manifest.json}
SOURCE_ARCHIVE=${US_ACS_SOURCE_ARCHIVE:-/lakebase/data/raw/fmp/_archive/us_abcm_fmp_raw_2005_2026.tar.gz}
DEPLOY_SETTINGS="$CLOUD/settings.aliyuncs.yaml"
VARIANT=us_abcm_r2_r3_aligned
PACK="$ROUND/cache/pack_${VARIANT}.pt"
TRAIN_YEARS=2019-2026
FORMAL_YEARS=2020-2026
RESUME_TRAIN_ONLY=${AQH_US_R2_RESUME_TRAIN_ONLY:-0}
RESUME_SOURCE_LOG=${AQH_US_R2_RESUME_SOURCE_LOG_DIR:-$LOG}

if [[ -n "${PYTHONOPTIMIZE:-}" && "$PYTHONOPTIMIZE" != 0 ]]; then
  echo "[us-r2] PYTHONOPTIMIZE 必须为空或 0；正式门依赖 Python assert" >&2
  exit 2
fi

mkdir -p "$ROUND" "$RUN_STATE_DIR" "$LOG"

case "$RESUME_TRAIN_ONLY" in
  0|1) ;;
  *) echo "[us-r2] AQH_US_R2_RESUME_TRAIN_ONLY 只能为 0/1" >&2; exit 2 ;;
esac

# H20 镜像的系统 torch 绑定特定 CPython；必须由部署命令显式指定个人 venv，
# 禁止静默回退到 Pod 系统解释器或另一个 ABI。
if [[ -z "${PY_BIN:-}" ]]; then
  echo "[us-r2] 必须显式设置 PY_BIN=/lakebase/panyue/aqh/.venv/bin/python3" >&2
  exit 2
fi
if [[ "$PY_BIN" = /* ]]; then
  PY="$PY_BIN"
else
  PY="$PWD/$PY_BIN"
fi
[[ -x "$PY" ]] || { echo "[us-r2] PY_BIN 不可执行: $PY" >&2; exit 2; }

PROJECT_REAL=$(readlink -f "$PWD" || true)
PY_PARENT=$(cd "$(dirname "$PY")" && pwd -P)
PY_PATH="$PY_PARENT/$(basename "$PY")"
case "$PROJECT_REAL" in
  /lakebase/panyue/*) ;;
  *) echo "[us-r2] 项目必须位于个人 Lakebase: $PROJECT_REAL" >&2; exit 4 ;;
esac
case "$PY_PATH" in
  "$PROJECT_REAL"/.venv/*) ;;
  *) echo "[us-r2] PY_BIN 路径必须位于当前项目个人 .venv: $PY_PATH" >&2; exit 4 ;;
esac

export AQH_COMPAT_DIR="$PWD/$CLOUD"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"

for command_name in cmp flock nvidia-smi readlink sha256sum; do
  command -v "$command_name" >/dev/null || {
    echo "[us-r2] 缺少运行命令: $command_name" >&2
    exit 2
  }
done

# 单 master 互斥；flock 随进程退出自动释放，不遗留假锁。
exec 9>"$ROUND/run_r2.lock"
flock -n 9 || { echo "[us-r2] 已有 master 持锁，拒绝重复启动" >&2; exit 3; }

printf '%s\n' "$$" > "$RUN_STATE_DIR/run_r2.pid.tmp"
mv "$RUN_STATE_DIR/run_r2.pid.tmp" "$RUN_STATE_DIR/run_r2.pid"
printf '255\n' > "$RUN_STATE_DIR/run_r2.exitcode.tmp"
mv "$RUN_STATE_DIR/run_r2.exitcode.tmp" "$RUN_STATE_DIR/run_r2.exitcode"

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
  echo "[us-r2] master 收到终止信号，清理当前子进程" >&2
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

echo "[us-r2] python=$PY variant=$VARIANT train_years=$TRAIN_YEARS formal_years=$FORMAL_YEARS pid=$$ state=$RUN_STATE_DIR logs=$LOG"

if [[ ! -f config/settings.yaml ]] || ! cmp -s "$DEPLOY_SETTINGS" config/settings.yaml; then
  echo "[us-r2] config/settings.yaml 必须与无密钥部署配置一致；先执行: cp $DEPLOY_SETTINGS config/settings.yaml" >&2
  exit 4
fi
echo "[us-r2] aliyuncs settings verified: config/settings.yaml"

EXPECTED_DATA_ROOT=${AQH_EXPECTED_DATA_ROOT:-/lakebase/panyue/aqh-data}
if [[ ! -L .data ]]; then
  echo "[us-r2] .data 必须是 Lakebase 数据根软链接，拒绝本地/上传残留实目录" >&2
  exit 4
fi
DATA_LINK=$(readlink .data || true)
if [[ "$DATA_LINK" != "../aqh-data" ]]; then
  echo "[us-r2] .data 必须指向个人 overlay 相对链接 ../aqh-data，实际=$DATA_LINK" >&2
  exit 4
fi
[[ -d "$EXPECTED_DATA_ROOT" ]] || {
  echo "[us-r2] AQH_EXPECTED_DATA_ROOT 不存在或不是目录: $EXPECTED_DATA_ROOT" >&2
  exit 4
}
ACTUAL_DATA_ROOT=$(readlink -f .data || true)
EXPECTED_DATA_ROOT=$(readlink -f "$EXPECTED_DATA_ROOT" || true)
if [[ -z "$ACTUAL_DATA_ROOT" || -z "$EXPECTED_DATA_ROOT" || \
      "$ACTUAL_DATA_ROOT" != "$EXPECTED_DATA_ROOT" ]]; then
  echo "[us-r2] .data 指向错误: actual=$ACTUAL_DATA_ROOT expected=$EXPECTED_DATA_ROOT" >&2
  exit 4
fi
case "$ACTUAL_DATA_ROOT" in
  /lakebase/panyue/*) ;;
  *) echo "[us-r2] 数据根不在批准的 Lakebase 命名空间: $ACTUAL_DATA_ROOT" >&2; exit 4 ;;
esac
echo "[us-r2] Lakebase data root verified: $ACTUAL_DATA_ROOT"

GATE_DIR=${US_ABCM_SCHEME1_GATE_LOG_DIR:-logs/us_abcm_data_gates}
"$PY" - "$GATE_DIR" <<'PY'
from __future__ import annotations

import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
run_id = (root / "gates.run_id").read_text(encoding="utf-8").strip()
exitcode = (root / "gates.exitcode").read_text(encoding="utf-8").strip()
complete = json.loads((root / "gates.complete").read_text(encoding="utf-8"))
assert exitcode == "0", exitcode
assert complete["state"] == "COMPLETE", complete
assert complete["run_id"] == run_id, (complete["run_id"], run_id)
for filename in (
    "raw_contract.log",
    "align_required_matrices.log",
    "dq_required_matrices.log",
    "data_preflight.log",
):
    path = root / filename
    assert path.is_file() and path.stat().st_size > 0, path
print("[us-r2] ECS scheme1 data gate verified", run_id)
PY

"$PY" -c 'import datetime, os, pathlib, sitecustomize, sys; project=pathlib.Path.cwd().resolve(); expected_prefix=(project/".venv").resolve(); actual_prefix=pathlib.Path(sys.prefix).resolve(); assert actual_prefix == expected_prefix, (actual_prefix, expected_prefix); expected=(pathlib.Path(os.environ["AQH_COMPAT_DIR"])/"sitecustomize.py").resolve(); actual=pathlib.Path(sitecustomize.__file__).resolve(); assert actual == expected, (actual, expected); assert datetime.UTC is datetime.timezone.utc; import numpy, pandas, pyarrow, sqlalchemy, torch, yaml; assert sys.version_info[:2] == (3, 10), sys.version; assert numpy.__version__ == "1.26.4"; assert pandas.__version__ == "2.2.3"; assert pyarrow.__version__ == "18.1.0"; assert yaml.__version__ == "6.0.2"; assert sqlalchemy.__version__ == "2.0.49"; assert torch.__version__ == "2.3.0.3.post1+cu121"; assert torch.version.cuda == "12.1"; print("[us-r2] runtime packages verified", sys.version.split()[0], numpy.__version__, pandas.__version__, pyarrow.__version__, sqlalchemy.__version__, torch.__version__)'

mapfile -t GPU_INFO < <(nvidia-smi \
  --query-gpu=index,name,uuid,memory.total \
  --format=csv,noheader)
if [[ "${#GPU_INFO[@]}" -ne 2 ]]; then
  echo "[us-r2] 要求恰好 2 张 H20，实际 GPU 数=${#GPU_INFO[@]}" >&2
  printf '%s\n' "${GPU_INFO[@]}" >&2
  exit 4
fi
for line in "${GPU_INFO[@]}"; do
  if [[ "$line" != *H20* ]]; then
    echo "[us-r2] GPU 型号不是 H20: $line" >&2
    exit 4
  fi
done
printf '[us-r2] GPU %s\n' "${GPU_INFO[@]}"
"$PY" -c 'import torch; assert torch.cuda.is_available(); assert torch.cuda.device_count() == 2; assert all("H20" in torch.cuda.get_device_name(i) for i in range(2)); print("[us-r2] torch GPUs:", [torch.cuda.get_device_name(i) for i in range(2)])'

{
  date -Is
  "$PY" -VV
  "$PY" -c 'import datetime, numpy, pandas, pyarrow, sitecustomize, sqlalchemy, torch, yaml; print("sitecustomize", sitecustomize.__file__); print("UTC_identity", datetime.UTC is datetime.timezone.utc); print("numpy", numpy.__version__, numpy.__file__); print("pandas", pandas.__version__, pandas.__file__); print("pyarrow", pyarrow.__version__, pyarrow.__file__); print("yaml", yaml.__version__, yaml.__file__); print("sqlalchemy", sqlalchemy.__version__, sqlalchemy.__file__); print("torch", torch.__version__, torch.__file__, "cuda", torch.version.cuda); print(torch.__config__.show())'
  "$PY" -m pip freeze
  nvidia-smi --query-gpu=index,name,uuid,driver_version,memory.total --format=csv,noheader
  sha256sum \
    "$AQH_COMPAT_DIR/sitecustomize.py" \
    "$CLOUD/run_r2_aliyun.sh" \
    "$CLOUD/validate_required_matrices.py" \
    "$DEPLOY_SETTINGS" \
    "$TRAINER" \
    "$EXP/factor_r1.py" \
    "$EXP/factor.py"
} > "$LOG/environment.txt.tmp"
mv "$LOG/environment.txt.tmp" "$LOG/environment.txt"

# 共享 Pod 上不得挤占或终止其他训练。任何已有 CUDA compute 进程都阻塞本轮启动；
# 如需排队，由外层调度在 GPU 真正空闲后重新执行本脚本。
GPU_COMPUTE=$(nvidia-smi \
  --query-compute-apps=pid,process_name,used_gpu_memory \
  --format=csv,noheader,nounits)
if [[ -n "$GPU_COMPUTE" ]]; then
  echo "[us-r2] GPU 当前已有 compute 进程，拒绝叠加训练:" >&2
  printf '%s\n' "$GPU_COMPUTE" >&2
  exit 4
fi
echo "[us-r2] GPU idle gate PASS"

echo "[us-r2] committed FMP refilter audit + immutable archive"
"$PY" "$REFILTER_VALIDATOR" \
  --manifest "$REFILTER_MANIFEST" --archive "$SOURCE_ARCHIVE" \
  2>&1 | tee "$LOG/refilter_audit.log"

if [[ "$RESUME_TRAIN_ONLY" == 0 ]]; then
  echo "[us-r2] 0/9 data-preflight + 7 个输入/1 个官方 calendar matrix 全水位 DQ"
  "$PY" "$TRAINER" data-preflight --path weekly --round r2 \
    2>&1 | tee "$LOG/data_preflight.log"
  "$PY" "$DQ_VALIDATOR" --matrix-root .data/matrix --report-root logs/dq_reports/dq \
    2>&1 | tee "$LOG/dq_required_matrices.log"

  echo "[us-r2] 1/9 deterministic selftest"
  "$PY" "$TRAINER" selftest --path weekly --round r2 \
    2>&1 | tee "$LOG/selftest.log"

  echo "[us-r2] 2/9 actual-data CPU(float64) vs CUDA(float32) KNN availability parity"
  "$PY" "$TRAINER" knn-parity --path weekly --round r2 \
    --end 2016-12-30 --days 520 --max-symbols 300 \
    2>&1 | tee "$LOG/knn_parity.log"

  echo "[us-r2] 3/9 build one identity-bound pack"
  if [[ ! -f "$PACK" ]]; then
    "$PY" "$TRAINER" build-pack --path weekly --round r2 --knn-device cuda \
      2>&1 | tee "$LOG/build_pack_${VARIANT}.log"
  else
    echo "[us-r2] pack 已存在；smoke/load 将严格校验 path/variant/code/pack SHA256: $PACK"
  fi
  [[ -s "$PACK" ]] || { echo "[us-r2] pack 缺失或为空: $PACK" >&2; exit 4; }

  echo "[us-r2] 4/9 2019 cold-start smoke on GPU0"
  CUDA_VISIBLE_DEVICES=0 "$PY" "$TRAINER" smoke \
    --path weekly --round r2 --year 2019 \
    --max-symbols 300 --max-epochs 2 --max-train-days 60 --device cuda:0 \
    2>&1 | tee "$LOG/smoke_${VARIANT}.log"

  {
    date -Is
    sha256sum "$PACK" "$TRAINER" "$EXP/factor_r1.py" "$EXP/factor.py"
  } > "$LOG/pretrain_gate.ok.tmp"
  mv "$LOG/pretrain_gate.ok.tmp" "$LOG/pretrain_gate.ok"
else
  echo "[us-r2] resume-train-only: 从只读来源复用已通过的 preflight/DQ/selftest/KNN/smoke: $RESUME_SOURCE_LOG"
  for required in \
    "$RESUME_SOURCE_LOG/data_preflight.log" \
    "$RESUME_SOURCE_LOG/dq_required_matrices.log" \
    "$RESUME_SOURCE_LOG/selftest.log" \
    "$RESUME_SOURCE_LOG/knn_parity.log" \
    "$RESUME_SOURCE_LOG/pretrain_gate.ok" \
    "$PACK"; do
    [[ -s "$required" ]] || { echo "[us-r2] resume 门缺少既有产物: $required" >&2; exit 4; }
  done
  # 即使跳过重型门，也重新执行轻量 data-preflight；pack 在 dag/load 时再次验 identity。
  "$PY" "$TRAINER" data-preflight --path weekly --round r2 \
    2>&1 | tee "$LOG/data_preflight_resume.log"
fi

echo "[us-r2] 5/9 train five seed chains on two H20 (2+1+1+1 disjoint ownership)"
# 每个 worker 独占自己的 seed 集；每条 seed 的 2019→2026 由同一个 dag 严格串行。
gpu0_worker0() {
  "$PY" "$TRAINER" dag --path weekly --round r2 --years "$TRAIN_YEARS" \
    --seeds 990203,1729 --max-parallel 1 --gpu-ids 0
}
gpu0_worker1() {
  "$PY" "$TRAINER" dag --path weekly --round r2 --years "$TRAIN_YEARS" \
    --seeds 1447 --max-parallel 1 --gpu-ids 0
}
gpu1_worker0() {
  "$PY" "$TRAINER" dag --path weekly --round r2 --years "$TRAIN_YEARS" \
    --seeds 3407 --max-parallel 1 --gpu-ids 1
}
gpu1_worker1() {
  "$PY" "$TRAINER" dag --path weekly --round r2 --years "$TRAIN_YEARS" \
    --seeds 42 --max-parallel 1 --gpu-ids 1
}

gpu0_worker0 > "$LOG/gpu0_worker0.log" 2>&1 & PID00=$!
gpu0_worker1 > "$LOG/gpu0_worker1.log" 2>&1 & PID01=$!
gpu1_worker0 > "$LOG/gpu1_worker0.log" 2>&1 & PID10=$!
gpu1_worker1 > "$LOG/gpu1_worker1.log" 2>&1 & PID11=$!
CHILD_PIDS=("$PID00" "$PID01" "$PID10" "$PID11")
printf '%s\n' "$PID00" > "$LOG/gpu0_worker0.pid"
printf '%s\n' "$PID01" > "$LOG/gpu0_worker1.pid"
printf '%s\n' "$PID10" > "$LOG/gpu1_worker0.pid"
printf '%s\n' "$PID11" > "$LOG/gpu1_worker1.pid"

set +e
wait "$PID00"; RC00=$?
wait "$PID01"; RC01=$?
wait "$PID10"; RC10=$?
wait "$PID11"; RC11=$?
set -e
CHILD_PIDS=()
for item in \
  "gpu0_worker0:$RC00" \
  "gpu0_worker1:$RC01" \
  "gpu1_worker0:$RC10" \
  "gpu1_worker1:$RC11"; do
  name=${item%%:*}
  rc=${item##*:}
  printf '%s\n' "$rc" > "$LOG/${name}.exitcode.tmp"
  mv "$LOG/${name}.exitcode.tmp" "$LOG/${name}.exitcode"
done
if [[ "$RC00" -ne 0 || "$RC01" -ne 0 || "$RC10" -ne 0 || "$RC11" -ne 0 ]]; then
  echo "[us-r2] worker 失败: gpu0=($RC00,$RC01) gpu1=($RC10,$RC11)" >&2
  exit 5
fi

echo "[us-r2] 6/9 verify 40 annual checkpoints and zero resume"
"$PY" "$TRAINER" verify --path weekly --round r2 --years "$TRAIN_YEARS" \
  2>&1 | tee "$LOG/verify_${VARIANT}.log"

echo "[us-r2] 7/9 serving inference on GPU0"
CUDA_VISIBLE_DEVICES=0 "$PY" "$TRAINER" infer --path weekly --round r2 \
  --years "$TRAIN_YEARS" --device cuda:0 \
  > "$LOG/infer_gpu0.log" 2>&1 & IPID=$!
CHILD_PIDS=("$IPID")
set +e
wait "$IPID"; IRC=$?
set -e
CHILD_PIDS=()
printf '%s\n' "$IRC" > "$LOG/infer_gpu0.exitcode.tmp"
mv "$LOG/infer_gpu0.exitcode.tmp" "$LOG/infer_gpu0.exitcode"
if [[ "$IRC" -ne 0 ]]; then
  echo "[us-r2] infer 失败: gpu0=$IRC" >&2
  exit 6
fi

echo "[us-r2] 8/9 verify 80 serving files"
"$PY" "$TRAINER" verify-serving --path weekly --round r2 --years "$TRAIN_YEARS" \
  2>&1 | tee "$LOG/verify_serving_${VARIANT}.log"

echo "[us-r2] 9/9 exact five-seed formal for 2020-2026"
"$PY" "$TRAINER" formal --path weekly --round r2 --years "$FORMAL_YEARS" \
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
    raise RuntimeError(f"checkpoint variant exact-set mismatch: {sorted(variant_dirs)} != {[variant]}")
expected_checkpoints = {
    checkpoint_root / str(year) / f"seed_{seed}.pt"
    for year in internal_years
    for seed in seeds
}
actual_checkpoints = set(checkpoint_root.glob("*/*.pt"))

serving_stage_root = round_dir / "results" / "stage1_serving"
serving_root = serving_stage_root / variant
serving_variant_dirs = {path.name for path in serving_stage_root.iterdir() if path.is_dir()}
if serving_variant_dirs != {variant}:
    raise RuntimeError(f"serving variant exact-set mismatch: {sorted(serving_variant_dirs)} != {[variant]}")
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
            f"{label} exact-set mismatch: missing={missing[:10]}, unexpected={unexpected[:10]}"
        )


require_exact("checkpoints", actual_checkpoints, expected_checkpoints)
require_exact("serving", actual_serving, expected_serving)
require_exact("formal", actual_formals, expected_formals)
counts = (len(actual_checkpoints), len(actual_serving), len(actual_formals))
if counts != (40, 80, 1):
    raise RuntimeError(f"artifact counts mismatch: {counts} != (40, 80, 1)")

resume_files = sorted(checkpoint_root.rglob("*.resume.pt"))
temp_files = sorted(path for path in round_dir.rglob("*") if path.is_file() and ".tmp" in path.name)
if resume_files:
    raise RuntimeError(f"formal checkpoint tree contains resume files: {[str(path) for path in resume_files[:10]]}")
if temp_files:
    raise RuntimeError(f"round tree contains temporary files: {[str(path) for path in temp_files[:10]]}")

if not formal_meta_path.is_file():
    raise RuntimeError(f"formal identity meta missing: {formal_meta_path}")
meta = json.loads(formal_meta_path.read_text(encoding="utf-8"))
if not isinstance(meta, dict):
    raise RuntimeError(f"formal identity meta is not an object: {formal_meta_path}")
if meta.get("variant") != variant:
    raise RuntimeError(f"formal variant mismatch: {meta.get('variant')!r} != {variant!r}")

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

echo "[us-r2] COMPLETE: 40 checkpoints + 80 serving files + 1 formal parquet"
