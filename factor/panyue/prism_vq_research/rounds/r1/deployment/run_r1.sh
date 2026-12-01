#!/usr/bin/env bash
# PRISM-VQ r1 GPU Pod 启动脚本 (SPEC.3 / SPEC.7.4)。
# 一个变体: 阶段一 (种子 42) → 阶段二 5 个种子并行 → 集成打分。
# 用法 (AQH 根目录, 由 aliyuncs launch 起):
#   bash factor/panyue/prism_vq_research/rounds/r1/deployment/run_r1.sh <variant> <stage1_gpu> <g0> <g1> <g2> <g3> <g4>
# 训练器自带断点续训 (P14): 中断后原命令重跑即从最近一轮继续; 已完成的阶段自动跳过。
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$SCRIPT_DIR/../../../../../.."

PY=${PY_BIN:-/lakebase/envs/torch29-cu128-py310/bin/python}
# Pod 有 240 个 vCPU, torch 默认按核数开线程, 多进程并行时 CPU 侧会严重超额订阅 (selftest 实测 >240s → 13s)
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-8}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-8}
T=factor/panyue/prism_vq_research/exploration/train_r1.py
LOG=factor/panyue/prism_vq_research/rounds/r1/logs
VARIANT=${1:?variant}
S1_GPU=${2:?stage1 gpu}
shift 2
if [[ $# -ne 5 ]]; then
  echo "[r1] 需要 5 个阶段二 GPU 编号, 实得 $#" >&2
  exit 2
fi
SEED_GPUS=("$@")
mkdir -p "$LOG"

"$PY" -c "import torch, sys; assert torch.cuda.is_available(), 'no cuda'; print('[r1] torch', torch.__version__, 'gpus', torch.cuda.device_count(), sys.version.split()[0])"
test -f factor/panyue/prism_vq_research/rounds/r1/cache/pack/meta.json || { echo "[r1] 训练包缺失" >&2; exit 3; }

echo "[r1] $VARIANT stage1 on cuda:$S1_GPU $(date '+%F %T')"
"$PY" "$T" stage1 --variant "$VARIANT" --device "cuda:$S1_GPU"

pids=()
for seed in 0 1 2 3 4; do
  g=${SEED_GPUS[$seed]}
  echo "[r1] $VARIANT stage2 seed $seed on cuda:$g $(date '+%F %T')"
  "$PY" "$T" stage2 --variant "$VARIANT" --seed "$seed" --device "cuda:$g" \
    > "$LOG/${VARIANT}_stage2_s${seed}.out" 2>&1 &
  pids+=("$!")
done
rc=0
for p in "${pids[@]}"; do
  wait "$p" || rc=1
done
if [[ $rc -ne 0 ]]; then
  echo "[r1] $VARIANT 有阶段二种子失败, 见 $LOG/${VARIANT}_stage2_s*.out" >&2
  exit 1
fi
"$PY" "$T" ensemble --variant "$VARIANT"
echo "[r1] $VARIANT 完成 $(date '+%F %T')"
