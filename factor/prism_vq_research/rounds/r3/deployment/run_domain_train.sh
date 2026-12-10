#!/usr/bin/env bash
# PRISM-VQ 分域冷启动训练通用 GPU Pod 启动脚本 (SPEC.4.10–4.12): 训练池 = 可投 ∩ 研究域月末成分, 模型年各自冷启动, 共用 r3 训练包。
# 用法 (AQH 根目录, 由 aliyuncs launch 起, 外层用 setpriv 以 panyue uid 运行):
#   ROUND=r3_tech DOMAIN=科技 bash factor/panyue/prism_vq_research/rounds/r3/deployment/run_domain_train.sh \
#       --configs h05_l20 --variants style6 --gpus 0 1 2 3 4 5 6 7 --slots-per-gpu 1 [--reverse --status schedule_status_pod1.json] [--years ...]
#
# 断点中继 (P14) 同 run_r3_cold.sh: 训练器每轮末原子写断点; 调度器状态从文件重建、失败自动重试; 本脚本守护调度器最多重启 MAX_RESTARTS 次。
# 同一 Pod 可同时跑多个域 (各自一个本脚本): MPS 守护进程共用, 退出时只在本人已无其他训练进程时才关闭。
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$SCRIPT_DIR/../../../../../.."

: "${ROUND:?需要 ROUND (如 r3_tech)}"
: "${DOMAIN:?需要 DOMAIN (研究域中文名, 如 科技)}"
PY=${PY_BIN:-/lakebase/envs/torch29-cu128-py310/bin/python}
MAX_RESTARTS=${MAX_RESTARTS:-5}
TAG="[$ROUND]"
export PRISM_ROUND="$ROUND"
export PRISM_PACK_ROUND=r3        # 共用 rounds/r3/cache/pack (不复制)
export PRISM_WARM_START=0         # 冷启动
export PRISM_TRAIN_DOMAIN="$DOMAIN"
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-4}
export CUDA_MPS_PIPE_DIRECTORY=${CUDA_MPS_PIPE_DIRECTORY:-/tmp/mps-panyue/pipe}
export CUDA_MPS_LOG_DIRECTORY=${CUDA_MPS_LOG_DIRECTORY:-/tmp/mps-panyue/log}
mkdir -p "$CUDA_MPS_PIPE_DIRECTORY" "$CUDA_MPS_LOG_DIRECTORY"

start_mps() {
  if ! echo get_server_list | nvidia-cuda-mps-control >/dev/null 2>&1; then
    nvidia-cuda-mps-control -d && sleep 2
    echo "$TAG MPS 守护进程已启动 ($CUDA_MPS_PIPE_DIRECTORY)"
  fi
}
stop_mps_if_idle() {
  if ! command -v pgrep >/dev/null 2>&1 || pgrep -u "$(id -u)" -f "[t]rain_r2.py" >/dev/null 2>&1; then
    echo "$TAG 仍有其他训练进程 (或无法判断), 保留 MPS"
  else
    echo quit | nvidia-cuda-mps-control >/dev/null 2>&1 || true
  fi
}
trap stop_mps_if_idle EXIT

test -f factor/panyue/prism_vq_research/rounds/r3/cache/pack/meta.json || { echo "$TAG 训练包缺失" >&2; exit 3; }
echo "$TAG 域 $DOMAIN, 冷启动, 训练包 r3"

for attempt in $(seq 1 "$MAX_RESTARTS"); do
  start_mps
  "$PY" -c "import torch; assert torch.cuda.is_available(); torch.zeros(1, device='cuda'); print('$TAG torch', torch.__version__, 'gpus', torch.cuda.device_count())" || {
    echo "$TAG CUDA 不可用 (MPS 可能异常), 稍后重试" >&2; sleep 30; continue; }
  "$PY" factor/panyue/prism_vq_research/exploration/train_r2.py schedule "$@"
  rc=$?
  if [[ $rc -eq 0 ]]; then
    echo "$TAG 全部完成 $(date '+%F %T')"
    exit 0
  fi
  echo "$TAG 调度器退出 rc=$rc, 第 $attempt/$MAX_RESTARTS 次重启 $(date '+%F %T')" >&2
  sleep 60
done
echo "$TAG 重启 $MAX_RESTARTS 次仍未完成, 停止" >&2
exit 1
