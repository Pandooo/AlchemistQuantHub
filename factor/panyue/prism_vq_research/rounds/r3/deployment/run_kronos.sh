#!/usr/bin/env bash
# PRISM-VQ r3 Kronos 对照 (SPEC.4.8): GPU Pod 上按股票分片抽冻结表征。
# 用法 (AQH 根目录, 由 aliyuncs launch 起, 外层 setpriv 以 panyue uid 运行):
#   bash factor/panyue/prism_vq_research/rounds/r3/deployment/run_kronos.sh
# 每张卡一个进程, 先 small 后 base; 分片文件已存在则跳过 (可重跑续做)。
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$SCRIPT_DIR/../../../../../.."

PY=${PY_BIN:-/lakebase/envs/torch29-cu128-py310/bin/python}
N=${N_SHARDS:-8}
MODELS=${MODELS:-"small base"}
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-8}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-8}
LOG=factor/panyue/prism_vq_research/rounds/r3/kronos/logs
mkdir -p "$LOG"

pids=()
for ((g = 0; g < N; g++)); do
  (
    for m in $MODELS; do
      "$PY" factor/panyue/prism_vq_research/exploration/kronos_r3.py embed --model "$m" \
        --shard "$g" --n-shards "$N" --device "cuda:$g" >> "$LOG/embed_${m}_shard${g}.log" 2>&1 \
        || echo "FAIL $m shard $g" >> "$LOG/embed_${m}_shard${g}.log"
    done
  ) &
  pids+=("$!")
done
wait "${pids[@]}"
grep -h "完成\|FAIL\|Trace" "$LOG"/embed_*.log
echo "ALL_DONE"
