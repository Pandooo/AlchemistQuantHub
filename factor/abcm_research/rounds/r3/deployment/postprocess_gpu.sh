#!/usr/bin/env bash
# r3 Stage-2 GPU 段：Stage-1 收口、KNN240 数值标签、双树共用 LONG raw weak。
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

POST=factor/panyue/abcm_research/exploration/postprocess_r3.py
ROUND=factor/panyue/abcm_research/rounds/r3
LOG="$ROUND/logs/postprocess_gpu"
INTERNAL_YEARS=2017-2026
FORMAL_YEARS=2018-2026
mkdir -p "$LOG"

# H20 镜像固定为 CPython3.10；复用 Stage-1 已验证的 datetime.UTC
# 兼容层，并显式把项目根放入 import 路径。
export AQH_COMPAT_DIR="$PWD/factor/panyue/abcm_research/exploration/runtime/aliyuncs"
export PYTHONPATH="$AQH_COMPAT_DIR:$PWD${PYTHONPATH:+:$PYTHONPATH}"

command -v flock >/dev/null || { echo "[r3-post-gpu] 缺 flock" >&2; exit 2; }
exec 9>"$ROUND/run_r3_postprocess_gpu.lock"
flock -n 9 || { echo "[r3-post-gpu] 已有 GPU postprocess master 持锁" >&2; exit 3; }

echo "$$" > "$ROUND/run_r3_postprocess_gpu.pid.tmp"
mv "$ROUND/run_r3_postprocess_gpu.pid.tmp" "$ROUND/run_r3_postprocess_gpu.pid"
echo 255 > "$ROUND/run_r3_postprocess_gpu.exitcode.tmp"
mv "$ROUND/run_r3_postprocess_gpu.exitcode.tmp" "$ROUND/run_r3_postprocess_gpu.exitcode"
on_exit() {
  local rc=$?
  echo "$rc" > "$ROUND/run_r3_postprocess_gpu.exitcode.tmp"
  mv "$ROUND/run_r3_postprocess_gpu.exitcode.tmp" "$ROUND/run_r3_postprocess_gpu.exitcode"
}
trap on_exit EXIT

EXPECTED_DATA_ROOT=${AQH_EXPECTED_DATA_ROOT:-/lakebase/panyue/aqh-data}
[[ -L .data ]] || { echo "[r3-post-gpu] .data 必须是 Lakebase 软链接" >&2; exit 4; }
ACTUAL_DATA_ROOT=$(readlink -f .data)
EXPECTED_DATA_ROOT=$(readlink -f "$EXPECTED_DATA_ROOT")
[[ "$ACTUAL_DATA_ROOT" == "$EXPECTED_DATA_ROOT" ]] || {
  echo "[r3-post-gpu] .data 身份不符: $ACTUAL_DATA_ROOT != $EXPECTED_DATA_ROOT" >&2
  exit 4
}

[[ "$(cat "$ROUND/run_r3.exitcode" 2>/dev/null || true)" == 0 ]] || {
  echo "[r3-post-gpu] Stage-1 master 未以 0 完成" >&2
  exit 4
}
[[ "$(find "$ROUND/checkpoints/stage1" -type f -name 'seed_*.pt' ! -name '*.resume.pt' | wc -l | tr -d ' ')" == 150 ]] || {
  echo "[r3-post-gpu] checkpoint 不是 150/150" >&2
  exit 4
}
[[ "$(find "$ROUND/checkpoints/stage1" -type f -name '*.resume.pt' | wc -l | tr -d ' ')" == 0 ]] || {
  echo "[r3-post-gpu] 仍有 resume checkpoint" >&2
  exit 4
}
[[ "$(find "$ROUND/results/stage1_serving" -type f \( -name 'seed_*_score.parquet' -o -name 'seed_*_weak.npz' \) | wc -l | tr -d ' ')" == 300 ]] || {
  echo "[r3-post-gpu] serving 不是 300/300" >&2
  exit 4
}

mapfile -t GPU_INFO < <(nvidia-smi --query-gpu=index,name,memory.total --format=csv,noheader)
[[ "${#GPU_INFO[@]}" == 2 ]] || { printf '%s\n' "${GPU_INFO[@]}" >&2; exit 4; }
for line in "${GPU_INFO[@]}"; do
  [[ "$line" == *H20* ]] || { echo "[r3-post-gpu] 非 H20: $line" >&2; exit 4; }
done
printf '[r3-post-gpu] GPU %s\n' "${GPU_INFO[@]}"
"$PY" -c 'import datetime, os, pathlib, sitecustomize; expected=(pathlib.Path(os.environ["AQH_COMPAT_DIR"])/"sitecustomize.py").resolve(); actual=pathlib.Path(sitecustomize.__file__).resolve(); assert actual == expected, (actual, expected); assert datetime.UTC is datetime.timezone.utc; import numpy, pandas, pyarrow, torch; assert torch.cuda.is_available() and torch.cuda.device_count() == 2; print("runtime", numpy.__version__, pandas.__version__, pyarrow.__version__, torch.__version__)'

echo "[r3-post-gpu] 1/3 收口 15 seed score + 3 path ensemble"
"$PY" "$POST" consolidate-stage1 --round r3 \
  --years "$INTERNAL_YEARS" --formal-years "$FORMAL_YEARS" \
  2>&1 | tee "$LOG/consolidate_stage1.log"

echo "[r3-post-gpu] 2/3 GPU0 构建唯一 KNN240 数值标签"
CUDA_VISIBLE_DEVICES=0 "$PY" "$POST" build-label-cache --round r3 \
  --backend torch --device cuda:0 --corr-window 240 --top-k 30 \
  --close-source matrix 2>&1 | tee "$LOG/build_label_cache.log"

echo "[r3-post-gpu] 3/3 四个互斥 worker 生成 LONG raw-unmasked weak"
gpu0_worker0() {
  CUDA_VISIBLE_DEVICES=0 "$PY" "$POST" long-infer --round r3 --path weekly \
    --model-years "$INTERNAL_YEARS" --seeds 990203,1729,42 --device cuda:0
  CUDA_VISIBLE_DEVICES=0 "$PY" "$POST" long-infer --round r3 --path daily \
    --model-years "$INTERNAL_YEARS" --seeds 1729 --device cuda:0
}
gpu0_worker1() {
  CUDA_VISIBLE_DEVICES=0 "$PY" "$POST" long-infer --round r3 --path weekly \
    --model-years "$INTERNAL_YEARS" --seeds 1447 --device cuda:0
  CUDA_VISIBLE_DEVICES=0 "$PY" "$POST" long-infer --round r3 --path intraday \
    --model-years "$INTERNAL_YEARS" --seeds 3407,1447 --device cuda:0
  CUDA_VISIBLE_DEVICES=0 "$PY" "$POST" long-infer --round r3 --path daily \
    --model-years "$INTERNAL_YEARS" --seeds 3407 --device cuda:0
}
gpu1_worker0() {
  CUDA_VISIBLE_DEVICES=1 "$PY" "$POST" long-infer --round r3 --path intraday \
    --model-years "$INTERNAL_YEARS" --seeds 990203,1729,42 --device cuda:0
  CUDA_VISIBLE_DEVICES=1 "$PY" "$POST" long-infer --round r3 --path weekly \
    --model-years "$INTERNAL_YEARS" --seeds 3407 --device cuda:0
}
gpu1_worker1() {
  CUDA_VISIBLE_DEVICES=1 "$PY" "$POST" long-infer --round r3 --path daily \
    --model-years "$INTERNAL_YEARS" --seeds 990203,1447,42 --device cuda:0
}

gpu0_worker0 > "$LOG/gpu0_worker0.log" 2>&1 & PID00=$!
gpu0_worker1 > "$LOG/gpu0_worker1.log" 2>&1 & PID01=$!
gpu1_worker0 > "$LOG/gpu1_worker0.log" 2>&1 & PID10=$!
gpu1_worker1 > "$LOG/gpu1_worker1.log" 2>&1 & PID11=$!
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
printf '%s\n' "$RC00" > "$LOG/gpu0_worker0.exitcode"
printf '%s\n' "$RC01" > "$LOG/gpu0_worker1.exitcode"
printf '%s\n' "$RC10" > "$LOG/gpu1_worker0.exitcode"
printf '%s\n' "$RC11" > "$LOG/gpu1_worker1.exitcode"
if [[ "$RC00" -ne 0 || "$RC01" -ne 0 || "$RC10" -ne 0 || "$RC11" -ne 0 ]]; then
  echo "[r3-post-gpu] LONG worker 失败: $RC00/$RC01/$RC10/$RC11" >&2
  exit 5
fi

LONG_ROOT="$ROUND/cache/postprocess_r3/long"
MANIFEST_COUNT=0
TARGET_COUNT=0
for path in weekly daily intraday; do
  for model_year in {2017..2026}; do
    for seed in 990203 1729 42 1447 3407; do
      for calendar_year in $(seq $((model_year - 11)) "$model_year"); do
        manifest="$LONG_ROOT/$path/model_year=$model_year/seed=$seed/calendar_year=$calendar_year/manifest.json"
        if [[ -s "$manifest" ]]; then
          MANIFEST_COUNT=$((MANIFEST_COUNT + 1))
          if [[ "$calendar_year" == "$model_year" ]]; then
            TARGET_COUNT=$((TARGET_COUNT + 1))
          fi
        fi
      done
    done
  done
done
[[ "$MANIFEST_COUNT" == 1800 ]] || {
  echo "[r3-post-gpu] LONG manifest 数 $MANIFEST_COUNT != 1800" >&2
  exit 6
}
[[ "$TARGET_COUNT" == 150 ]] || {
  echo "[r3-post-gpu] LONG target chunk 数 $TARGET_COUNT != 150" >&2
  exit 6
}
echo "[r3-post-gpu] PASS: labels + 18 Stage-1 scores + 1800 LONG chunks"
