#!/usr/bin/env bash
# r3: weekly/daily/intraday × 5 seed 年链，显式分配到 2×H20。
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$(cd "$SCRIPT_DIR/../../../../../.." && pwd)"

if [[ -n "${PY_BIN:-}" ]]; then
  PY="$PY_BIN"
elif [[ -x /environment/miniconda3/bin/python ]]; then
  PY=/environment/miniconda3/bin/python
elif [[ -x .venv/bin/python3 ]]; then
  PY=.venv/bin/python3
else
  PY=python3
fi

EXP=factor/panyue/abcm_research/exploration
RUNTIME=factor/panyue/abcm_research/exploration/runtime/aliyuncs
ROUND=factor/panyue/abcm_research/rounds/r3
LOG="$ROUND/logs"
TRAINER="$EXP/train_r2.py"
DQ_VALIDATOR="$EXP/validate_required_matrices.py"
# 2017 是 server-aligned warm-start pre-roll；正式因子发布从 2018 开始。
TRAIN_YEARS=2017-2026
FORMAL_YEARS=2018-2026
RESUME_TRAIN_ONLY=${AQH_R3_RESUME_TRAIN_ONLY:-0}
mkdir -p "$LOG"

case "$RESUME_TRAIN_ONLY" in
  0|1) ;;
  *) echo "[r3] AQH_R3_RESUME_TRAIN_ONLY 只能为 0/1" >&2; exit 2 ;;
esac

# 当前 H20 镜像的 Alibaba torch 绑定 CPython3.10；sitecustomize 只补
# datetime.UTC == timezone.utc 等价别名。项目根同时显式进入 import 路径。
export AQH_COMPAT_DIR="$PWD/$RUNTIME"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"

# 单 master 互斥；flock 随进程退出自动释放，不遗留“假在跑”锁。
command -v flock >/dev/null || { echo "[r3] 缺 flock，拒绝无锁启动" >&2; exit 2; }
exec 9>"$ROUND/run_r3.lock"
flock -n 9 || { echo "[r3] 已有 master 持锁，拒绝重复启动" >&2; exit 3; }

echo "$$" > "$ROUND/run_r3.pid.tmp"
mv "$ROUND/run_r3.pid.tmp" "$ROUND/run_r3.pid"
echo "255" > "$ROUND/run_r3.exitcode.tmp"  # running/unknown；仅 EXIT trap 写最终 rc
mv "$ROUND/run_r3.exitcode.tmp" "$ROUND/run_r3.exitcode"
on_exit() {
  local rc=$?
  echo "$rc" > "$ROUND/run_r3.exitcode.tmp"
  mv "$ROUND/run_r3.exitcode.tmp" "$ROUND/run_r3.exitcode"
}
trap on_exit EXIT

echo "[r3] python=$PY train_years=$TRAIN_YEARS formal_years=$FORMAL_YEARS pid=$$"

EXPECTED_DATA_ROOT=${AQH_EXPECTED_DATA_ROOT:-/lakebase/data}
if [[ ! -L .data ]]; then
  echo "[r3] .data 必须是 Lakebase 数据根软链接，拒绝本地/上传残留实目录" >&2
  exit 4
fi
ACTUAL_DATA_ROOT=$(readlink -f .data)
EXPECTED_DATA_ROOT=$(readlink -f "$EXPECTED_DATA_ROOT")
if [[ -z "$ACTUAL_DATA_ROOT" || -z "$EXPECTED_DATA_ROOT" || \
      "$ACTUAL_DATA_ROOT" != "$EXPECTED_DATA_ROOT" ]]; then
  echo "[r3] .data 指向错误: actual=$ACTUAL_DATA_ROOT expected=$EXPECTED_DATA_ROOT" >&2
  exit 4
fi
echo "[r3] Lakebase data root verified: $ACTUAL_DATA_ROOT"

"$PY" -c 'import datetime, os, pathlib, sitecustomize, sys; expected=(pathlib.Path(os.environ["AQH_COMPAT_DIR"])/"sitecustomize.py").resolve(); actual=pathlib.Path(sitecustomize.__file__).resolve(); assert actual == expected, (actual, expected); assert datetime.UTC is datetime.timezone.utc; import numpy, pandas, pyarrow, sqlalchemy, torch, yaml; assert numpy.__version__ == "1.26.4"; assert pandas.__version__ == "2.2.3"; assert pyarrow.__version__ == "18.1.0"; assert yaml.__version__ == "6.0.2"; assert sqlalchemy.__version__ == "2.0.49"; assert torch.__version__ == "2.3.0.3.post1+cu121"; assert torch.version.cuda == "12.1"; print("[r3] runtime packages verified", sys.version.split()[0], numpy.__version__, pandas.__version__, pyarrow.__version__, sqlalchemy.__version__, torch.__version__)'

variant_for() {
  case "$1" in
    weekly) echo weekly_r3_server_aligned ;;
    daily) echo daily_r3_faithful ;;
    intraday) echo intraday30m_r3_faithful ;;
    *) return 2 ;;
  esac
}

if [[ "$RESUME_TRAIN_ONLY" == 0 ]]; then
  echo "[r3] 0/9 preflight + generic matrix audit + full-watermark 8+48 DQ"
  for path in weekly daily intraday; do
    "$PY" "$TRAINER" data-preflight --path "$path" --round r3 \
      2>&1 | tee "$LOG/data_preflight_${path}.log"
  done

  MATRIX_AUDIT_JSON="$LOG/matrix_audit_before_train.json"
  "$PY" -m quant_core.matrix --json audit > "$MATRIX_AUDIT_JSON.tmp"
  mv "$MATRIX_AUDIT_JSON.tmp" "$MATRIX_AUDIT_JSON"
  "$PY" -c 'import json, pathlib, sys; report=json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")); valid=report.get("ok") is True and isinstance(report.get("findings"), list) and isinstance(report.get("matrix_count"), int); sys.exit("matrix audit FAIL: " + json.dumps(report.get("findings"), ensure_ascii=False)) if not valid else print("[r3] matrix audit PASS: {} matrices, {} findings".format(report["matrix_count"], len(report["findings"])))' "$MATRIX_AUDIT_JSON"

  "$PY" "$DQ_VALIDATOR" --matrix-root .data/matrix --report-root logs/dq_reports/dq \
    2>&1 | tee "$LOG/dq_required_matrices.log"
else
  echo "[r3] resume-train-only: 复用本轮已通过的 preflight/matrix audit/DQ"
  for required in \
    "$LOG/matrix_audit_before_train.json" \
    "$LOG/dq_required_matrices.log"; do
    [[ -s "$required" ]] || { echo "[r3] resume 门缺少既有审计产物: $required" >&2; exit 4; }
  done
fi

mapfile -t GPU_INFO < <(nvidia-smi \
  --query-gpu=index,name,uuid,memory.total \
  --format=csv,noheader)
if [[ "${#GPU_INFO[@]}" -ne 2 ]]; then
  echo "[r3] 要求恰好 2 张 H20，实际 GPU 数=${#GPU_INFO[@]}" >&2
  printf '%s\n' "${GPU_INFO[@]}" >&2
  exit 4
fi
for line in "${GPU_INFO[@]}"; do
  if [[ "$line" != *H20* ]]; then
    echo "[r3] GPU 型号不是 H20: $line" >&2
    exit 4
  fi
done
printf '[r3] GPU %s\n' "${GPU_INFO[@]}"
"$PY" -c 'import torch; assert torch.cuda.is_available(); assert torch.cuda.device_count() == 2; print("[r3] torch GPUs:", [torch.cuda.get_device_name(i) for i in range(2)])'

{
  date -Is
  "$PY" -VV
  "$PY" -c 'import datetime, numpy, pandas, pyarrow, sitecustomize, sqlalchemy, torch, yaml; print("sitecustomize", sitecustomize.__file__); print("UTC_identity", datetime.UTC is datetime.timezone.utc); print("numpy", numpy.__version__, numpy.__file__); print("pandas", pandas.__version__, pandas.__file__); print("pyarrow", pyarrow.__version__, pyarrow.__file__); print("yaml", yaml.__version__, yaml.__file__); print("sqlalchemy", sqlalchemy.__version__, sqlalchemy.__file__); print("torch", torch.__version__, torch.__file__, "cuda", torch.version.cuda); print(torch.__config__.show())'
  "$PY" -m pip freeze
  nvidia-smi --query-gpu=index,name,uuid,driver_version,memory.total --format=csv,noheader
  sha256sum "$AQH_COMPAT_DIR/sitecustomize.py"
} > "$LOG/environment.txt.tmp"
mv "$LOG/environment.txt.tmp" "$LOG/environment.txt"

if [[ "$RESUME_TRAIN_ONLY" == 0 ]]; then
  echo "[r3] 1/9 deterministic selftest"
  "$PY" "$TRAINER" selftest --path weekly --round r3 2>&1 | tee "$LOG/selftest.log"

  echo "[r3] 2/9 actual-data CPU(float64) vs CUDA(float32) KNN availability parity"
  "$PY" "$TRAINER" knn-parity --path weekly --round r3 \
    --end 2016-12-30 --days 520 --max-symbols 300 \
    2>&1 | tee "$LOG/knn_parity.log"

  echo "[r3] 3/9 build three clean packs"
  for path in weekly daily intraday; do
    variant=$(variant_for "$path")
    pack="$ROUND/cache/pack_${variant}.pt"
    if [[ ! -f "$pack" ]]; then
      "$PY" "$TRAINER" build-pack --path "$path" --round r3 --knn-device cuda \
        2>&1 | tee "$LOG/build_pack_${variant}.log"
    else
      echo "[r3] pack 已存在，后续 load 将校验 path/variant/code SHA256: $pack"
    fi
  done

  echo "[r3] 4/9 three path 2017 cold-start smoke on GPU0"
  for path in weekly daily intraday; do
    variant=$(variant_for "$path")
    CUDA_VISIBLE_DEVICES=0 "$PY" "$TRAINER" smoke \
      --path "$path" --round r3 --year 2017 \
      --max-symbols 300 --max-epochs 2 --max-train-days 60 --device cuda:0 \
      2>&1 | tee "$LOG/smoke_${variant}.log"
  done
else
  echo "[r3] resume-train-only: 校验并复用三条已指纹化 pack"
  for path in weekly daily intraday; do
    pack="$ROUND/cache/pack_$(variant_for "$path").pt"
    [[ -s "$pack" ]] || { echo "[r3] resume 门缺少 pack: $pack" >&2; exit 4; }
  done
fi

echo "[r3] 5/9 train 15 seed chains on two H20 (two disjoint workers per GPU)"
# 四个 worker 的 (path,seed) 所有权互斥；同 seed 的 2017→2026 仍由单个 dag 串行。
gpu0_worker0() {
  "$PY" "$TRAINER" dag --path weekly --round r3 --years "$TRAIN_YEARS" \
    --seeds 990203,1729,42 --max-parallel 1 --gpu-ids 0
  "$PY" "$TRAINER" dag --path intraday --round r3 --years "$TRAIN_YEARS" \
    --seeds 3407 --max-parallel 1 --gpu-ids 0
  "$PY" "$TRAINER" dag --path daily --round r3 --years "$TRAIN_YEARS" \
    --seeds 1729 --max-parallel 1 --gpu-ids 0
}
gpu0_worker1() {
  "$PY" "$TRAINER" dag --path weekly --round r3 --years "$TRAIN_YEARS" \
    --seeds 1447 --max-parallel 1 --gpu-ids 0
  "$PY" "$TRAINER" dag --path intraday --round r3 --years "$TRAIN_YEARS" \
    --seeds 1447 --max-parallel 1 --gpu-ids 0
}
gpu1_worker0() {
  "$PY" "$TRAINER" dag --path intraday --round r3 --years "$TRAIN_YEARS" \
    --seeds 990203,1729,42 --max-parallel 1 --gpu-ids 1
  "$PY" "$TRAINER" dag --path weekly --round r3 --years "$TRAIN_YEARS" \
    --seeds 3407 --max-parallel 1 --gpu-ids 1
  "$PY" "$TRAINER" dag --path daily --round r3 --years "$TRAIN_YEARS" \
    --seeds 3407 --max-parallel 1 --gpu-ids 1
}
gpu1_worker1() {
  "$PY" "$TRAINER" dag --path daily --round r3 --years "$TRAIN_YEARS" \
    --seeds 990203,1447,42 --max-parallel 1 --gpu-ids 1
}

gpu0_worker0 > "$LOG/gpu0_worker0.log" 2>&1 & PID00=$!
gpu0_worker1 > "$LOG/gpu0_worker1.log" 2>&1 & PID01=$!
gpu1_worker0 > "$LOG/gpu1_worker0.log" 2>&1 & PID10=$!
gpu1_worker1 > "$LOG/gpu1_worker1.log" 2>&1 & PID11=$!
echo "$PID00" > "$LOG/gpu0_worker0.pid"
echo "$PID01" > "$LOG/gpu0_worker1.pid"
echo "$PID10" > "$LOG/gpu1_worker0.pid"
echo "$PID11" > "$LOG/gpu1_worker1.pid"

set +e
wait "$PID00"; RC00=$?
wait "$PID01"; RC01=$?
wait "$PID10"; RC10=$?
wait "$PID11"; RC11=$?
set -e
echo "$RC00" > "$LOG/gpu0_worker0.exitcode"
echo "$RC01" > "$LOG/gpu0_worker1.exitcode"
echo "$RC10" > "$LOG/gpu1_worker0.exitcode"
echo "$RC11" > "$LOG/gpu1_worker1.exitcode"
if [[ "$RC00" -ne 0 || "$RC01" -ne 0 || "$RC10" -ne 0 || "$RC11" -ne 0 ]]; then
  echo "[r3] worker 失败: gpu0=($RC00,$RC01) gpu1=($RC10,$RC11)" >&2
  exit 5
fi

echo "[r3] 6/9 verify 150 annual checkpoints and zero resume"
for path in weekly daily intraday; do
  "$PY" "$TRAINER" verify --path "$path" --round r3 --years "$TRAIN_YEARS" \
    2>&1 | tee "$LOG/verify_$(variant_for "$path").log"
done

echo "[r3] 7/9 serving inference (two GPU supervisors)"
infer_gpu0() {
  CUDA_VISIBLE_DEVICES=0 "$PY" "$TRAINER" infer --path weekly --round r3 \
    --years "$TRAIN_YEARS" --device cuda:0
  CUDA_VISIBLE_DEVICES=0 "$PY" "$TRAINER" infer --path daily --round r3 \
    --years "$TRAIN_YEARS" --device cuda:0
}
infer_gpu1() {
  CUDA_VISIBLE_DEVICES=1 "$PY" "$TRAINER" infer --path intraday --round r3 \
    --years "$TRAIN_YEARS" --device cuda:0
}
infer_gpu0 > "$LOG/infer_gpu0.log" 2>&1 & IPID0=$!
infer_gpu1 > "$LOG/infer_gpu1.log" 2>&1 & IPID1=$!
set +e
wait "$IPID0"; IRC0=$?
wait "$IPID1"; IRC1=$?
set -e
if [[ "$IRC0" -ne 0 || "$IRC1" -ne 0 ]]; then
  echo "[r3] infer 失败: gpu0=$IRC0 gpu1=$IRC1" >&2
  exit 6
fi

echo "[r3] 8/9 verify 300 serving files"
for path in weekly daily intraday; do
  "$PY" "$TRAINER" verify-serving --path "$path" --round r3 --years "$TRAIN_YEARS" \
    2>&1 | tee "$LOG/verify_serving_$(variant_for "$path").log"
done

echo "[r3] 9/9 exact five-seed formal for 2018-2026 on all three paths"
for path in weekly daily intraday; do
  "$PY" "$TRAINER" formal --path "$path" --round r3 --years "$FORMAL_YEARS" \
    2>&1 | tee "$LOG/formal_$(variant_for "$path").log"
done

"$PY" - "$ROUND" <<'PY' 2>&1 | tee "$LOG/final_artifact_gate.log"
from pathlib import Path
import sys

import pandas as pd

round_dir = Path(sys.argv[1])
variants = (
    "weekly_r3_server_aligned",
    "daily_r3_faithful",
    "intraday30m_r3_faithful",
)
internal_years = range(2017, 2027)
formal_years = range(2018, 2027)
seeds = (990203, 3407, 1729, 1447, 42)

checkpoint_root = round_dir / "checkpoints" / "stage1"
expected_checkpoints = {
    checkpoint_root / variant / str(year) / f"seed_{seed}.pt"
    for variant in variants for year in internal_years for seed in seeds
}
actual_checkpoints = set(checkpoint_root.glob("*/*/seed_*.pt"))

serving_root = round_dir / "results" / "stage1_serving"
expected_serving = {
    path
    for variant in variants for year in internal_years for seed in seeds
    for path in (
        serving_root / variant / str(year) / f"seed_{seed}_score.parquet",
        serving_root / variant / str(year) / f"seed_{seed}_weak.npz",
    )
}
actual_serving = set(serving_root.glob("*/*/seed_*_score.parquet"))
actual_serving.update(serving_root.glob("*/*/seed_*_weak.npz"))

formal_root = round_dir / "results" / "stage2_tree_subset"
expected_formals = {
    formal_root / f"formal_{variant}_factor.parquet" for variant in variants
}
actual_formals = set(formal_root.glob("formal_*_factor.parquet"))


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
if counts != (150, 300, 3):
    raise RuntimeError(f"artifact counts mismatch: {counts} != (150, 300, 3)")

for path in sorted(actual_formals):
    frame = pd.read_parquet(path)
    if frame.empty or frame.shape[1] == 0:
        raise RuntimeError(f"formal parquet is empty: {path} shape={frame.shape}")
    if not isinstance(frame.index, pd.DatetimeIndex):
        raise RuntimeError(f"formal index is not DatetimeIndex: {path}")
    if frame.index.has_duplicates:
        raise RuntimeError(f"formal parquet has duplicate index: {path}")
    if not frame.index.is_monotonic_increasing:
        raise RuntimeError(f"formal parquet index is not monotonic: {path}")
    present_years = sorted(set(int(year) for year in frame.index.year))
    expected_years = list(formal_years)
    if present_years != expected_years:
        raise RuntimeError(
            f"formal publication years mismatch: {path} "
            f"{present_years} != {expected_years}"
        )
    if frame.index.min() < pd.Timestamp("2018-01-01"):
        raise RuntimeError(
            f"formal contains pre-2018 rows: {path} first={frame.index.min()}"
        )
    print(
        f"[r3] formal readback PASS: {path} shape={frame.shape} "
        f"range={frame.index.min().date()}..{frame.index.max().date()}"
    )

print("[r3] final artifact gate PASS: checkpoints=150 serving=300 formal=3")
PY

echo "[r3] COMPLETE: 150 checkpoints + 300 serving files + 3 formal parquets"
