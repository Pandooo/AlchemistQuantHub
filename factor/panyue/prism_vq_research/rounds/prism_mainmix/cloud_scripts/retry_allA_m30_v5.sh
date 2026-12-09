#!/bin/bash
# 全A 30 分钟线单任务补救 v4 (以本人账号启动, 不再切换身份): 先等其余池的延伸推理全部完成 (按池放行优先), 再等 3 张空闲整卡。
# 其余口径同 retry_failed_m30_v2.sh (整卡空闲 >= 69 GB, 主卡 + 两张分钟线分片卡, 可扩展显存段)。
# 用法: retry_allA_m30_v4.sh <year> <seed> [错峰秒数]
# 错峰: 多个任务同时判定同一批卡空闲会抢到同一组卡, 第 N 个任务延迟 N x 240 秒再找卡。
set -u
YEAR=$1
SEED=$2
OFFSET=${3:-0}
PROJ=/lakebase/panyue/aqh/factor/panyue/prism_vq_research
CODE=/lakebase/panyue/aqh/logs/runs/prism_mainmix_20261203/mix_code
ARMS=/lakebase/panyue/aqh/logs/runs/prism_mainmix_20261203/mix_arms.json
LATEST=$PROJ/rounds/prism_mainmix/latest
export PRISM_R2_PROJECT="$PROJ"
export PRISM_R5_ARMS="$ARMS"
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 PYTHONUNBUFFERED=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

deadline=$(( $(date +%s) + 64800 ))
while :; do
  n=$(ls -d "$LATEST"/PRISM_VQ_MIX_*/complete.json 2>/dev/null | grep -vc "PRISM_VQ_MIX_allA_m30")
  if [ "$n" -ge 33 ]; then
    echo "other inference complete ($n) at $(date -Is)"
    break
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "timeout waiting for other inference; count=$n" >&2
    exit 2
  fi
  sleep 60
done

[ "$OFFSET" -gt 0 ] && { echo "stagger $OFFSET s"; sleep "$OFFSET"; }

while :; do
  ids=$(nvidia-smi --query-gpu=index,memory.used,memory.free --format=csv,noheader,nounits \
        | awk -F', ' '$2 < 1000 && $3 >= 69000 {print $1}' | head -3 | tr '\n' ' ')
  n=$(echo $ids | wc -w)
  if [ "$n" -eq 3 ]; then
    export CUDA_VISIBLE_DEVICES=$(echo $ids | tr ' ' ',')
    echo "devices=$CUDA_VISIBLE_DEVICES at $(date -Is)"
    break
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "timeout waiting for 3 idle GPUs; last ids=[$ids]" >&2
    exit 2
  fi
  sleep 30
done

cd "$CODE"
exec /lakebase/envs/torch29-cu128-py310/bin/python train_r4.py seed \
  --round PRISM_VQ_MIX_allA_m30 --year "$YEAR" --seed "$SEED" --device cuda:0
