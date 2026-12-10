#!/usr/bin/env bash
# PRISM-VQ r5 (SPEC.4.23) GPU Pod 启动脚本: 候选版本由 exploration/r5_arms.json 定义 (训练器启动时载入), 每个 (版本, 模型年, 种子) 一个进程。
# 用法 (AQH 根目录, 由 aliyuncs launch 起, 外层 setpriv 以 panyue uid 运行):
#   SEEDS="0 1" PER_GPU=5 LAUNCH_GAP=8 bash factor/panyue/prism_vq_research/rounds/r5/deployment/run_r5.sh r5_lib r5_cat
# 环境变量: GPUS (默认 "0 1 2 3 4 5 6 7")、PER_GPU (默认 5)、LAUNCH_GAP (相邻任务启动间隔秒, 默认 8)、SEEDS (默认 "0 1 2 3 4"; 筛选用 "0 1")、
#          YEARS (默认 2016…2026)、ENSEMBLE (1 = 结束后在云端集成拼接; 默认 0, 集成在本机 eval_r5.py 做)、AQH_ROOT / CODE_DIR (代码副本目录)。
# 任务顺序: 先按种子、再按模型年、再按版本 —— 各版本的同一 (模型年, 种子) 相邻启动, 中途停下也能配对比较。
# 断点中继 (P14): 训练器每轮末原子写断点, 进程中断后重跑同一命令即从断点续训; 本脚本对失败任务再重试一轮。
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "${AQH_ROOT:-$SCRIPT_DIR/../../../../../..}"

PY=${PY_BIN:-/lakebase/envs/torch29-cu128-py310/bin/python}
T=${CODE_DIR:-factor/panyue/prism_vq_research/exploration}/train_r4.py
R=factor/panyue/prism_vq_research/rounds
read -r -a GPU_LIST <<< "${GPUS:-0 1 2 3 4 5 6 7}"
PER_GPU=${PER_GPU:-5}
MAX=$(( ${#GPU_LIST[@]} * PER_GPU ))
TAG="[r5 $(hostname)]"
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-4}
export CUDA_MPS_PIPE_DIRECTORY=${CUDA_MPS_PIPE_DIRECTORY:-/tmp/mps-panyue/pipe}
export CUDA_MPS_LOG_DIRECTORY=${CUDA_MPS_LOG_DIRECTORY:-/tmp/mps-panyue/log}
mkdir -p "$CUDA_MPS_PIPE_DIRECTORY" "$CUDA_MPS_LOG_DIRECTORY"
[[ $# -gt 0 ]] || { echo "需要版本名参数 (见 r5_arms.json)" >&2; exit 2; }

# USE_MPS=0: 不起 / 不停 MPS (与他人共用 Pod 时; SPEC.4.37), 默认 1 = 原行为
if [[ "${USE_MPS:-1}" == 1 ]] && ! echo get_server_list | nvidia-cuda-mps-control >/dev/null 2>&1; then
  nvidia-cuda-mps-control -d && sleep 2 && echo "$TAG MPS 已启动"
fi
stop_mps_if_idle() {
  [[ "${USE_MPS:-1}" == 1 ]] || return 0
  if ! command -v pgrep >/dev/null 2>&1 || pgrep -u "$(id -u)" -f "[t]rain_r[24].py" >/dev/null 2>&1; then
    echo "$TAG 仍有其他训练进程 (或无法判断), 保留 MPS"
  else
    echo quit | nvidia-cuda-mps-control >/dev/null 2>&1 || true
  fi
}
trap stop_mps_if_idle EXIT

read -r -a SEED_LIST <<< "${SEEDS:-0 1 2 3 4}"
read -r -a YEAR_LIST <<< "${YEARS:-$(seq -s ' ' 2016 2026)}"
TASKS=()
for s in "${SEED_LIST[@]}"; do
  for y in "${YEAR_LIST[@]}"; do
    for rnd in "$@"; do TASKS+=("$rnd $y $s"); done
  done
done
if [[ ${REVERSE:-0} == 1 ]]; then
  for (( a=0, b=${#TASKS[@]}-1; a<b; a++, b-- )); do t=${TASKS[a]}; TASKS[a]=${TASKS[b]}; TASKS[b]=$t; done
fi

pick_gpu() {   # 本 Pod 可用卡里空闲显存最多的一张 (轮转分卡会让完成快慢不一的卡挤进第 4 个全 A 训练包而 OOM)
  nvidia-smi --query-gpu=index,memory.free --format=csv,noheader,nounits | tr -d " " \
    | awk -F, -v ok=" ${GPU_LIST[*]} " 'index(ok, " "$1" ") {print}' | sort -t, -k2 -nr | head -1 | cut -d, -f1
}

run_task() {   # 轮次 年 种子 卡
  local out=$R/$1/logs/h05_l20/style6/Y$2/seed$3.out
  [[ -f $R/$1/preds/h05_l20/style6/Y$2/s$3.parquet ]] && return 0
  mkdir -p "$(dirname "$out")"
  "$PY" "$T" seed --round "$1" --year "$2" --seed "$3" --device "cuda:$4" >> "$out" 2>&1
  local rc=$?
  echo "$TAG $1 Y$2 s$3 rc=$rc $(date '+%T')"
}

for pass in 1 2; do
  echo "$TAG 第 $pass 轮 $(date '+%F %T'), 任务 ${#TASKS[@]}, 并发 $MAX"
  for t in "${TASKS[@]}"; do
    read -r rnd y s <<< "$t"
    [[ -f $R/$rnd/preds/h05_l20/style6/Y$y/s$s.parquet ]] && continue
    while (( $(jobs -rp | wc -l) >= MAX )); do wait -n; done
    run_task "$rnd" "$y" "$s" "$(pick_gpu)" &
    sleep "${LAUNCH_GAP:-8}"      # 等新进程把训练包上卡, 下一次按空闲显存选卡才准
  done
  wait
done

left=0
for t in "${TASKS[@]}"; do
  read -r rnd y s <<< "$t"
  [[ -f $R/$rnd/preds/h05_l20/style6/Y$y/s$s.parquet ]] || left=$(( left + 1 ))
done
echo "$TAG 结束 $(date '+%F %T'), 未完成任务 $left / ${#TASKS[@]}"
if [[ ${ENSEMBLE:-0} == 1 ]]; then
  for rnd in "$@"; do
    "$PY" "$T" ensemble --round "$rnd" && "$PY" "$T" stitch --round "$rnd"
  done
fi
exit 0
