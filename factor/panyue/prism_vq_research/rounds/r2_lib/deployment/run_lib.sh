#!/usr/bin/env bash
# PRISM-VQ 特征消融 (SPEC.4.17) GPU Pod 启动脚本: 输入特征换成标准因子库 415 个非 AI 因子, 沪深300 每年冷启动, 模型年 2016–2026。
# 训练包 = rounds/<ROUND>/cache/pack (build_pack_lib.py build 产出; 成分 / 标签 / 先验与 r2 相同), 只在 nffund-pod-1 运行 (用户 2026-12-01)。
# 用法 (AQH 根目录, 由 aliyuncs launch 起, 外层用 setpriv 以 panyue uid 运行):
#   ROUND=r2_librank bash factor/panyue/prism_vq_research/rounds/r2_lib/deployment/run_lib.sh \
#       --configs h05_l20 --variants style6 --gpus 0 1 2 3 4 5 6 7 --slots-per-gpu 2
# 环境变量 TRAINER: 训练器路径 (默认研究目录内; Pod 缓存了旧代码时用复制到新目录的副本, 同时设 PRISM_R2_PROJECT 指回研究目录)。
# 断点中继 (P14) 同 run_domain_train.sh; 同 Pod 多个轮次共用 MPS, 退出时只在本人已无训练进程时才关。
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "${AQH_ROOT:-$SCRIPT_DIR/../../../../../..}"

: "${ROUND:?需要 ROUND (r2_librank 或 r2_libraw)}"
PY=${PY_BIN:-/lakebase/envs/torch29-cu128-py310/bin/python}
T=${TRAINER:-factor/panyue/prism_vq_research/exploration/train_r2.py}
MAX_RESTARTS=${MAX_RESTARTS:-5}
TAG="[$ROUND]"
export PRISM_ROUND="$ROUND"
export PRISM_PACK_ROUND="$ROUND"  # 本轮次自己的训练包
export PRISM_WARM_START=0         # 冷启动
unset PRISM_TRAIN_DOMAIN          # 训练池即训练包成分 (逐日沪深300)
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-4}
export CUDA_MPS_PIPE_DIRECTORY=${CUDA_MPS_PIPE_DIRECTORY:-/tmp/mps-panyue/pipe}
export CUDA_MPS_LOG_DIRECTORY=${CUDA_MPS_LOG_DIRECTORY:-/tmp/mps-panyue/log}
mkdir -p "$CUDA_MPS_PIPE_DIRECTORY" "$CUDA_MPS_LOG_DIRECTORY"

# USE_MPS=0: 不起 MPS (与他人作业同卡、每卡只放少量进程时; 2026-12-02 r9 加, 默认 1 = 原行为)
start_mps() {
  [[ "${USE_MPS:-1}" == 1 ]] || return 0
  if ! echo get_server_list | nvidia-cuda-mps-control >/dev/null 2>&1; then
    nvidia-cuda-mps-control -d && sleep 2
    echo "$TAG MPS 守护进程已启动 ($CUDA_MPS_PIPE_DIRECTORY)"
  fi
}
stop_mps_if_idle() {
  [[ "${USE_MPS:-1}" == 1 ]] || return 0
  if ! command -v pgrep >/dev/null 2>&1 || pgrep -u "$(id -u)" -f "[t]rain_r2.py" >/dev/null 2>&1; then
    echo "$TAG 仍有其他训练进程 (或无法判断), 保留 MPS"
  else
    echo quit | nvidia-cuda-mps-control >/dev/null 2>&1 || true
  fi
}
trap stop_mps_if_idle EXIT

PK=factor/panyue/prism_vq_research/rounds/$ROUND/cache/pack
test -f "$PK/meta.json" -a -f "$PK/feat_raw.npy" || { echo "$TAG 训练包缺失 ($PK)" >&2; exit 3; }
echo "$TAG 训练包 $ROUND, 冷启动, 训练器 $T"

for attempt in $(seq 1 "$MAX_RESTARTS"); do
  start_mps
  "$PY" -c "import torch; assert torch.cuda.is_available(); torch.zeros(1, device='cuda'); print('$TAG torch', torch.__version__, 'gpus', torch.cuda.device_count())" || {
    echo "$TAG CUDA 不可用 (MPS 可能异常), 稍后重试" >&2; sleep 30; continue; }
  "$PY" "$T" schedule "$@"
  rc=$?
  if [[ $rc -eq 0 ]]; then
    "$PY" "$T" stitch --configs h05_l20 --variants style6
    echo "$TAG 全部完成 $(date '+%F %T')"
    exit 0
  fi
  echo "$TAG 调度器退出 rc=$rc, 第 $attempt/$MAX_RESTARTS 次重启 $(date '+%F %T')" >&2
  sleep 60
done
echo "$TAG 重启 $MAX_RESTARTS 次仍未完成, 停止" >&2
exit 1
