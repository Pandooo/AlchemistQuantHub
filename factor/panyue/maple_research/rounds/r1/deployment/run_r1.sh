#!/usr/bin/env bash
# MAPLE r1 GPU Pod 启动脚本 (SPEC.3 rolling / warm_start, SPEC.7.4)。
# 5 个种子各一条逐年热启动链 (2016–2026), 每条链一个进程、一张卡; 链与链互不依赖。
# 用法 (AQH 根目录, 由 aliyuncs launch 起, 外层用 setpriv 以 panyue uid 运行):
#   bash factor/panyue/maple_research/rounds/r1/deployment/run_r1.sh            # 默认卡 0–4
#   GPUS="3 4 5 6 7" bash .../run_r1.sh
# 断点中继 (P14): 训练器每轮末原子写断点、已完成的模型年跳过; 本脚本对每条链失败自动重起最多 MAX_RESTARTS 次。
# 若同 Pod 已有本账号的 CUDA MPS 守护 (如 PRISM-VQ 作业), 用同一管道目录加入, 不另起守护。
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$SCRIPT_DIR/../../../../../.."

PY=${PY_BIN:-/lakebase/envs/torch29-cu128-py310/bin/python}
MAX_RESTARTS=${MAX_RESTARTS:-5}
read -r -a GPU_LIST <<< "${GPUS:-0 1 2 3 4}"
SEEDS=(0 1 2 3 4)
R=factor/panyue/maple_research/rounds/r1
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-4}
if [[ -S "${CUDA_MPS_PIPE_DIRECTORY:-/tmp/mps-panyue/pipe}/control" ]]; then
  export CUDA_MPS_PIPE_DIRECTORY=${CUDA_MPS_PIPE_DIRECTORY:-/tmp/mps-panyue/pipe}
  export CUDA_MPS_LOG_DIRECTORY=${CUDA_MPS_LOG_DIRECTORY:-/tmp/mps-panyue/log}
  echo "[maple] 加入已有 MPS 守护 ($CUDA_MPS_PIPE_DIRECTORY)"
fi

test -f "$R/cache/pack/meta.json" || { echo "[maple] 训练包缺失" >&2; exit 3; }
mkdir -p "$R/logs"
"$PY" -c "import torch; assert torch.cuda.is_available(); print('[maple] torch', torch.__version__, 'gpus', torch.cuda.device_count())" || exit 4

run_chain() {
  local seed=$1 gpu=$2 rc=1
  for attempt in $(seq 1 "$MAX_RESTARTS"); do
    "$PY" factor/panyue/maple_research/exploration/train_maple.py chain --round r1 --seed "$seed" --device "cuda:$gpu"
    rc=$?
    if [[ $rc -eq 0 || $rc -eq 75 ]]; then return 0; fi      # 75 = 已有进程在跑这条链
    echo "[maple] 种子 $seed 退出 rc=$rc, 第 $attempt/$MAX_RESTARTS 次重启 $(date '+%F %T')" >&2
    sleep 30
  done
  return "$rc"
}

PIDS=()
for i in "${!SEEDS[@]}"; do
  gpu=${GPU_LIST[$((i % ${#GPU_LIST[@]}))]}
  run_chain "${SEEDS[$i]}" "$gpu" > "$R/logs/chain_s${SEEDS[$i]}.log" 2>&1 &
  PIDS+=($!)
  echo "[maple] 种子 ${SEEDS[$i]} → cuda:$gpu (pid $!)"
done
FAIL=0
for p in "${PIDS[@]}"; do
  wait "$p" || FAIL=$((FAIL + 1))
done
echo "[maple] 全部链结束 $(date '+%F %T'), 失败 $FAIL 条"
exit "$FAIL"
