#!/bin/bash
# 单任务补救 v2: 等待窗口 12h, 其余口径与 retry_failed_m30.sh 相同。
set -u
JOB=/lakebase/panyue/aqh/logs/jobs/prism-fix-allA-m30-2026-3
PROJ=/lakebase/panyue/aqh/factor/panyue/prism_vq_research
CODE=/lakebase/panyue/aqh/logs/runs/prism_mainmix_20261203/mix_code
ARMS=/lakebase/panyue/aqh/logs/runs/prism_mainmix_20261203/mix_arms.json
mkdir -p "$JOB"
export PRISM_R2_PROJECT="$PROJ"
export PRISM_R5_ARMS="$ARMS"
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 PYTHONUNBUFFERED=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

deadline=$(( $(date +%s) + 43200 ))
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
exec setpriv --reuid=1002 --regid=1002 --clear-groups \
  /lakebase/envs/torch29-cu128-py310/bin/python train_r4.py seed \
  --round PRISM_VQ_MIX_allA_m30 --year 2026 --seed 3 --device cuda:0
