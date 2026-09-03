#!/usr/bin/env bash
# r4: Stage-1 Weekly only; R3 唯一算法差异为 alpha/risk heads 16/16 -> 8/8。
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
ROUND=factor/panyue/abcm_research/rounds/r4
R3_ROUND=factor/panyue/abcm_research/rounds/r3
LOG="$ROUND/logs"
TRAINER="$EXP/train_r2.py"
VARIANT=weekly_r4_alpha8_risk8
PACK_VARIANT=weekly_r3_server_aligned
TRAIN_YEARS=2017-2026
FORMAL_YEARS=2018-2026
RESUME_TRAIN_ONLY=${AQH_R4_RESUME_TRAIN_ONLY:-0}
mkdir -p "$LOG"

case "$RESUME_TRAIN_ONLY" in
  0|1) ;;
  *) echo "[r4] AQH_R4_RESUME_TRAIN_ONLY 只能为 0/1" >&2; exit 2 ;;
esac

export AQH_COMPAT_DIR="$PWD/$RUNTIME"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"
# 禁止调用方残留 override 把 R2/R3/R4 的测试或子进程串进同一目录；每条
# trainer CLI 都由显式 --round 解析自己的 namespace。
unset AQH_FACTOR_ROUND_DIR
export AQH_R4_PACK_PATH="$PWD/$R3_ROUND/cache/pack_${PACK_VARIANT}.pt"

command -v flock >/dev/null || { echo "[r4] 缺 flock，拒绝无锁启动" >&2; exit 2; }
exec 9>"$ROUND/run_r4.lock"
flock -n 9 || { echo "[r4] 已有 master 持锁，拒绝重复启动" >&2; exit 3; }

echo "$$" > "$ROUND/run_r4.pid.tmp"
mv "$ROUND/run_r4.pid.tmp" "$ROUND/run_r4.pid"
echo 255 > "$ROUND/run_r4.exitcode.tmp"
mv "$ROUND/run_r4.exitcode.tmp" "$ROUND/run_r4.exitcode"
on_exit() {
  local rc=$?
  echo "$rc" > "$ROUND/run_r4.exitcode.tmp"
  mv "$ROUND/run_r4.exitcode.tmp" "$ROUND/run_r4.exitcode"
}
trap on_exit EXIT

echo "[r4] python=$PY variant=$VARIANT heads=8/8 train=$TRAIN_YEARS formal=$FORMAL_YEARS pid=$$"

# 项目 matrix/cache/checkpoint 仍在个人 overlay；只有 raw 必须整体指向公共数据集。
EXPECTED_PROJECT_DATA_ROOT=${AQH_EXPECTED_PROJECT_DATA_ROOT:-/lakebase/panyue/aqh-data}
EXPECTED_RAW_ROOT=${AQH_EXPECTED_RAW_ROOT:-/lakebase/data/raw}
if [[ ! -L .data ]]; then
  echo "[r4] .data 必须是 Lakebase 个人 overlay 软链接" >&2
  exit 4
fi
ACTUAL_PROJECT_DATA_ROOT=$(readlink -f .data)
EXPECTED_PROJECT_DATA_ROOT=$(readlink -f "$EXPECTED_PROJECT_DATA_ROOT")
ACTUAL_RAW_ROOT=$(readlink -f .data/raw)
EXPECTED_RAW_ROOT=$(readlink -f "$EXPECTED_RAW_ROOT")
if [[ "$ACTUAL_PROJECT_DATA_ROOT" != "$EXPECTED_PROJECT_DATA_ROOT" ]]; then
  echo "[r4] .data 指向错误: actual=$ACTUAL_PROJECT_DATA_ROOT expected=$EXPECTED_PROJECT_DATA_ROOT" >&2
  exit 4
fi
if [[ ! -L .data/raw || "$ACTUAL_RAW_ROOT" != "$EXPECTED_RAW_ROOT" ]]; then
  echo "[r4] .data/raw 必须整体链接公共 raw: actual=$ACTUAL_RAW_ROOT expected=$EXPECTED_RAW_ROOT" >&2
  exit 4
fi
echo "[r4] Lakebase roots verified: project=$ACTUAL_PROJECT_DATA_ROOT raw=$ACTUAL_RAW_ROOT"

"$PY" -c 'import datetime, os, pathlib, sitecustomize, sys; expected=(pathlib.Path(os.environ["AQH_COMPAT_DIR"])/"sitecustomize.py").resolve(); actual=pathlib.Path(sitecustomize.__file__).resolve(); assert actual == expected, (actual, expected); assert datetime.UTC is datetime.timezone.utc; import numpy, pandas, pyarrow, sqlalchemy, torch, yaml; assert numpy.__version__ == "1.26.4"; assert pandas.__version__ == "2.2.3"; assert pyarrow.__version__ == "18.1.0"; assert yaml.__version__ == "6.0.2"; assert sqlalchemy.__version__ == "2.0.49"; assert torch.__version__ == "2.3.0.3.post1+cu121"; assert torch.version.cuda == "12.1"; print("[r4] runtime packages verified", sys.version.split()[0], numpy.__version__, pandas.__version__, pyarrow.__version__, sqlalchemy.__version__, torch.__version__)'

mapfile -t GPU_INFO < <(nvidia-smi --query-gpu=index,name,uuid,memory.total --format=csv,noheader)
if [[ "${#GPU_INFO[@]}" -ne 2 ]]; then
  echo "[r4] 要求恰好 2 张 H20，实际 GPU 数=${#GPU_INFO[@]}" >&2
  printf '%s\n' "${GPU_INFO[@]}" >&2
  exit 4
fi
for line in "${GPU_INFO[@]}"; do
  [[ "$line" == *H20* ]] || { echo "[r4] GPU 型号不是 H20: $line" >&2; exit 4; }
done
printf '[r4] GPU %s\n' "${GPU_INFO[@]}"
"$PY" -c 'import torch; assert torch.cuda.is_available(); assert torch.cuda.device_count() == 2; print("[r4] torch GPUs:", [torch.cuda.get_device_name(i) for i in range(2)])'

{
  date -Is
  "$PY" -VV
  "$PY" -c 'import datetime, numpy, pandas, pyarrow, sitecustomize, sqlalchemy, torch, yaml; print("sitecustomize", sitecustomize.__file__); print("UTC_identity", datetime.UTC is datetime.timezone.utc); print("numpy", numpy.__version__, numpy.__file__); print("pandas", pandas.__version__, pandas.__file__); print("pyarrow", pyarrow.__version__, pyarrow.__file__); print("yaml", yaml.__version__, yaml.__file__); print("sqlalchemy", sqlalchemy.__version__, sqlalchemy.__file__); print("torch", torch.__version__, torch.__file__, "cuda", torch.version.cuda); print(torch.__config__.show())'
  "$PY" -m pip freeze
  nvidia-smi --query-gpu=index,name,uuid,driver_version,memory.total --format=csv,noheader
  sha256sum "$AQH_COMPAT_DIR/sitecustomize.py" "$TRAINER" "$EXP/factor_r2.py" "$AQH_R4_PACK_PATH"
} > "$LOG/environment.txt.tmp"
mv "$LOG/environment.txt.tmp" "$LOG/environment.txt"

if [[ "$RESUME_TRAIN_ONLY" == 0 ]]; then
  echo "[r4] 1/8 weekly data preflight"
  "$PY" "$TRAINER" data-preflight --path weekly --round r4 \
    2>&1 | tee "$LOG/data_preflight_weekly.log"

  echo "[r4] 2/8 deterministic selftest"
  "$PY" "$TRAINER" selftest --path weekly --round r4 \
    2>&1 | tee "$LOG/selftest.log"

  echo "[r4] 3/8 exact R3 weekly pack reuse gate"
  [[ -s "$AQH_R4_PACK_PATH" ]] || { echo "[r4] 缺 R3 weekly pack: $AQH_R4_PACK_PATH" >&2; exit 4; }
  "$PY" "$TRAINER" verify-pack --path weekly --round r4 \
    2>&1 | tee "$LOG/verify_pack.log"

  echo "[r4] 4/8 2017 clean-start smoke on GPU0"
  CUDA_VISIBLE_DEVICES=0 "$PY" "$TRAINER" smoke \
    --path weekly --round r4 --year 2017 \
    --max-symbols 300 --max-epochs 2 --max-train-days 60 --device cuda:0 \
    2>&1 | tee "$LOG/smoke_${VARIANT}.log"
else
  echo "[r4] resume-train-only: 只复用已通过的环境与 R3 weekly pack"
  [[ -s "$AQH_R4_PACK_PATH" ]] || { echo "[r4] 缺 R3 weekly pack: $AQH_R4_PACK_PATH" >&2; exit 4; }
  "$PY" "$TRAINER" verify-pack --path weekly --round r4 \
    2>&1 | tee "$LOG/verify_pack_resume.log"
fi

echo "[r4] 5/8 train five weekly seed chains with two workers per H20"
gpu0_worker0() {
  "$PY" "$TRAINER" dag --path weekly --round r4 --years "$TRAIN_YEARS" \
    --seeds 990203,42 --max-parallel 1 --gpu-ids 0
}
gpu0_worker1() {
  "$PY" "$TRAINER" dag --path weekly --round r4 --years "$TRAIN_YEARS" \
    --seeds 3407 --max-parallel 1 --gpu-ids 0
}
gpu1_worker0() {
  "$PY" "$TRAINER" dag --path weekly --round r4 --years "$TRAIN_YEARS" \
    --seeds 1729 --max-parallel 1 --gpu-ids 1
}
gpu1_worker1() {
  "$PY" "$TRAINER" dag --path weekly --round r4 --years "$TRAIN_YEARS" \
    --seeds 1447 --max-parallel 1 --gpu-ids 1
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
  echo "[r4] worker 失败: gpu0=($RC00,$RC01) gpu1=($RC10,$RC11)" >&2
  exit 5
fi

echo "[r4] 6/8 verify exact 50 checkpoints and zero resume"
"$PY" "$TRAINER" verify --path weekly --round r4 --years "$TRAIN_YEARS" \
  2>&1 | tee "$LOG/verify_${VARIANT}.log"

echo "[r4] 7/8 Stage-1 serving inference on two GPUs"
CUDA_VISIBLE_DEVICES=0 "$PY" "$TRAINER" infer --path weekly --round r4 \
  --years 2017-2021 --device cuda:0 > "$LOG/infer_gpu0.log" 2>&1 & IPID0=$!
CUDA_VISIBLE_DEVICES=1 "$PY" "$TRAINER" infer --path weekly --round r4 \
  --years 2022-2026 --device cuda:0 > "$LOG/infer_gpu1.log" 2>&1 & IPID1=$!
set +e
wait "$IPID0"; IRC0=$?
wait "$IPID1"; IRC1=$?
set -e
if [[ "$IRC0" -ne 0 || "$IRC1" -ne 0 ]]; then
  echo "[r4] infer 失败: gpu0=$IRC0 gpu1=$IRC1" >&2
  exit 6
fi
"$PY" "$TRAINER" verify-serving --path weekly --round r4 --years "$TRAIN_YEARS" \
  2>&1 | tee "$LOG/verify_serving_${VARIANT}.log"

echo "[r4] 8/8 exact five-seed Stage-1 formal for 2018-2026"
"$PY" "$TRAINER" formal --path weekly --round r4 --years "$FORMAL_YEARS" \
  2>&1 | tee "$LOG/formal_${VARIANT}.log"

"$PY" - "$ROUND" "$VARIANT" <<'PY' 2>&1 | tee "$LOG/final_artifact_gate.log"
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import torch

round_dir = Path(sys.argv[1])
variant = sys.argv[2]
internal_years = range(2017, 2027)
formal_years = range(2018, 2027)
seeds = (990203, 3407, 1729, 1447, 42)

checkpoint_root = round_dir / "checkpoints" / "stage1"
expected_checkpoints = {
    checkpoint_root / variant / str(year) / f"seed_{seed}.pt"
    for year in internal_years for seed in seeds
}
actual_checkpoints = set(checkpoint_root.glob("*/*/seed_*.pt"))

serving_root = round_dir / "results" / "stage1_serving"
expected_serving = {
    path
    for year in internal_years for seed in seeds
    for path in (
        serving_root / variant / str(year) / f"seed_{seed}_score.parquet",
        serving_root / variant / str(year) / f"seed_{seed}_weak.npz",
    )
}
actual_serving = set(serving_root.glob("*/*/seed_*_score.parquet"))
actual_serving.update(serving_root.glob("*/*/seed_*_weak.npz"))

formal_root = round_dir / "results" / "stage1_formal"
expected_formal = formal_root / f"formal_{variant}_factor.parquet"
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
require_exact("formal", actual_formals, {expected_formal})
if (len(actual_checkpoints), len(actual_serving), len(actual_formals)) != (50, 100, 1):
    raise RuntimeError("R4 artifact counts must be exactly (50, 100, 1)")

for path in sorted(actual_checkpoints):
    payload = torch.load(path, map_location="cpu", weights_only=False)
    manifest = payload.get("manifest", {})
    if (manifest.get("alpha_count"), manifest.get("risk_count")) != (8, 8):
        raise RuntimeError(f"checkpoint head dims are not 8/8: {path}")

for path in sorted(serving_root.glob("*/*/seed_*_weak.npz")):
    with np.load(path, allow_pickle=False) as weak:
        dims = (int(weak["alpha_dim"].item()), int(weak["risk_dim"].item()))
        if dims != (8, 8) or weak["weak"].shape[-1] != 16:
            raise RuntimeError(f"serving weak dims mismatch: {path} dims={dims}")

frame = pd.read_parquet(expected_formal)
if frame.empty or frame.shape[1] == 0:
    raise RuntimeError(f"formal parquet is empty: {expected_formal} shape={frame.shape}")
if not isinstance(frame.index, pd.DatetimeIndex):
    raise RuntimeError("formal index is not DatetimeIndex")
if frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
    raise RuntimeError("formal index is duplicated or non-monotonic")
if sorted(set(int(year) for year in frame.index.year)) != list(formal_years):
    raise RuntimeError("formal publication years must be exactly 2018-2026")
if frame.index.min() < pd.Timestamp("2018-01-01"):
    raise RuntimeError("formal contains pre-2018 rows")

forbidden = sorted(round_dir.glob("results/stage2*"))
if forbidden:
    raise RuntimeError(f"R4 must not create Stage-2 artifacts: {forbidden}")

print(
    f"[r4] final artifact gate PASS: checkpoints=50 serving=100 formal=1 "
    f"shape={frame.shape} range={frame.index.min().date()}..{frame.index.max().date()}"
)
PY

echo "[r4] COMPLETE: Stage-1 Weekly 8alpha+8risk; 50 checkpoints + 100 serving + 1 formal"
