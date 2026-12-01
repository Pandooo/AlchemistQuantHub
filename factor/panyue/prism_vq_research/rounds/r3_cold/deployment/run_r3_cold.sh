#!/usr/bin/env bash
# PRISM-VQ r3 冷启动对照 GPU Pod 启动脚本 (SPEC.4.9): 全 A, 模型年 2024–2026 每年冷启动, 共用 r3 训练包。
# 用法 (AQH 根目录, 由 aliyuncs launch 起, 外层用 setpriv 以 panyue uid 运行):
#   bash factor/panyue/prism_vq_research/rounds/r3_cold/deployment/run_r3_cold.sh --configs h05_l20 --variants style6 --years 2024 2025 2026 --gpus 0 1 2 3 4 5 6 7 --slots-per-gpu 1
#
# 断点中继 (P14) 三层:
#   1. 训练器每轮末原子写 .resume.pt, 进程重启从最近一轮续;
#   2. 调度器状态全部从文件重建 (阶段一 checkpoint / 种子 s{n}.json / 年度 summary.json), 失败任务自动重试 2 次;
#   3. 本脚本守护调度器: 调度器异常退出 (含 MPS 失效) 时重起 MPS 与调度器, 最多 MAX_RESTARTS 次。
# 整个作业被杀 (如 Pod 重启) 时, 本机轮询发现作业停止后人工重新 launch 本脚本 (训练器断点续训)。
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$SCRIPT_DIR/../../../../../.."

PY=${PY_BIN:-/lakebase/envs/torch29-cu128-py310/bin/python}
MAX_RESTARTS=${MAX_RESTARTS:-5}
export PRISM_ROUND=r3_cold     # 产物落 rounds/r3_cold/
export PRISM_PACK_ROUND=r3      # 共用 rounds/r3/cache/pack (不复制)
export PRISM_WARM_START=0       # 冷启动 (SPEC.4.9), 显式关掉热启动
# 全 A 每进程特征常驻显存约 16 GB; 冷启动三个模型年互相独立, 每卡 1 个进程; 每个进程 CPU 线程限 4 个
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-4}
# CUDA MPS: 不开时同卡多进程只是轮流占卡 (实测零增益); 私有管道目录, 不影响同 Pod 其他人的进程
export CUDA_MPS_PIPE_DIRECTORY=${CUDA_MPS_PIPE_DIRECTORY:-/tmp/mps-panyue/pipe}
export CUDA_MPS_LOG_DIRECTORY=${CUDA_MPS_LOG_DIRECTORY:-/tmp/mps-panyue/log}
mkdir -p "$CUDA_MPS_PIPE_DIRECTORY" "$CUDA_MPS_LOG_DIRECTORY"

start_mps() {
  if ! echo get_server_list | nvidia-cuda-mps-control >/dev/null 2>&1; then
    nvidia-cuda-mps-control -d && sleep 2
    echo "[r3_cold] MPS 守护进程已启动 ($CUDA_MPS_PIPE_DIRECTORY)"
  fi
}
stop_mps() { echo quit | nvidia-cuda-mps-control >/dev/null 2>&1 || true; }
trap stop_mps EXIT

test -f factor/panyue/prism_vq_research/rounds/r3/cache/pack/meta.json || { echo "[r3_cold] 训练包缺失" >&2; exit 3; }

for attempt in $(seq 1 "$MAX_RESTARTS"); do
  start_mps
  "$PY" -c "import torch; assert torch.cuda.is_available(); torch.zeros(1, device='cuda'); print('[r3_cold] torch', torch.__version__, 'gpus', torch.cuda.device_count())" || {
    echo "[r3_cold] CUDA 不可用 (MPS 可能异常), 重启 MPS" >&2; stop_mps; sleep 30; continue; }
  "$PY" factor/panyue/prism_vq_research/exploration/train_r2.py schedule "$@"
  rc=$?
  if [[ $rc -eq 0 ]]; then
    echo "[r3_cold] 全部完成 $(date '+%F %T')"
    exit 0
  fi
  echo "[r3_cold] 调度器退出 rc=$rc, 第 $attempt/$MAX_RESTARTS 次重启 $(date '+%F %T')" >&2
  stop_mps
  sleep 60
done
echo "[r3_cold] 重启 $MAX_RESTARTS 次仍未完成, 停止" >&2
exit 1
