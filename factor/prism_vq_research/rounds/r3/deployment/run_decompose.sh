#!/usr/bin/env bash
# PRISM-VQ 打分分解 GPU Pod 启动脚本 (SPEC.4.13): 用已存 checkpoint 逐模型年重新推理, 拆出 α / 先验项 / 隐因子项,
# 一致性门 (重新推理的预测 = 已落盘预测) 通过后按轮次拼接。不训练, 不改已有预测文件。
# 用法 (AQH 根目录, 由 aliyuncs launch 起, 外层用 setpriv 以 panyue uid 运行):
#   bash factor/panyue/prism_vq_research/rounds/r3/deployment/run_decompose.sh r2: r3: r3_csi500:中证500 r3_chinext:创业板
# 参数 = 轮次:训练域 (域为空表示不限域); r2 用 r2 训练包, 其余共用 r3 训练包。
# 环境变量: GPUS (默认 "0 1 2 3 4 5 6 7")、PER_GPU (每卡并发, 默认 3)、YEARS (默认 2016–2026);
#   AQH_ROOT / TRAINER: 代码副本放在别处时指定 AQH 根与训练器路径 (Pod 缓存了被整文件替换的旧代码时,
#   把代码复制到 Pod 没访问过的新目录运行, 同时设 PRISM_R2_PROJECT 指回研究目录)。
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "${AQH_ROOT:-$SCRIPT_DIR/../../../../../..}"

PY=${PY_BIN:-/lakebase/envs/torch29-cu128-py310/bin/python}
T=${TRAINER:-factor/panyue/prism_vq_research/exploration/train_r2.py}
R=factor/panyue/prism_vq_research/rounds
read -r -a GPU_LIST <<< "${GPUS:-0 1 2 3 4 5 6 7}"
PER_GPU=${PER_GPU:-3}
YEARS=${YEARS:-"2016 2017 2018 2019 2020 2021 2022 2023 2024 2025 2026"}
MAX=$(( ${#GPU_LIST[@]} * PER_GPU ))
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-4}
[[ $# -gt 0 ]] || { echo "需要至少一个 轮次:域 参数" >&2; exit 2; }

run_one() {   # 轮次 域 年 卡
  local round=$1 dom=$2 y=$3 g=$4 pack=r3 out
  [[ $round == r2 ]] && pack=r2
  out=$R/$round/logs/h05_l20/style6/Y$y/decompose.out
  mkdir -p "$(dirname "$out")"
  PRISM_ROUND=$round PRISM_PACK_ROUND=$pack PRISM_TRAIN_DOMAIN=$dom \
    "$PY" "$T" decompose --config h05_l20 --variant style6 --year "$y" --device "cuda:$g" > "$out" 2>&1
  echo "$round Y$y rc=$?"
}

echo "[decompose] 开始 $(date '+%F %T'), 并发 $MAX, 参数 $*"
i=0
for spec in "$@"; do
  round=${spec%%:*}; dom=${spec#*:}
  for y in $YEARS; do
    while (( $(jobs -rp | wc -l) >= MAX )); do wait -n; done
    run_one "$round" "$dom" "$y" "${GPU_LIST[$(( i % ${#GPU_LIST[@]} ))]}" &
    i=$(( i + 1 ))
    sleep 2
  done
done
wait

fail=0
for spec in "$@"; do
  round=${spec%%:*}
  for y in $YEARS; do
    [[ -f $R/$round/preds/h05_l20/style6/Y$y/decomp_ensemble.parquet ]] || { echo "[decompose] 缺 $round Y$y" >&2; fail=1; }
  done
  PRISM_ROUND=$round "$PY" "$T" stitch-decomp --configs h05_l20 --variants style6 || fail=1
done
echo "[decompose] 结束 $(date '+%F %T') fail=$fail"
exit $fail
