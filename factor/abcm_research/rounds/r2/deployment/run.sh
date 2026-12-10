#!/usr/bin/env bash
# abcm_research r2 (weekly_r2_faithful) — aliyuncs GPU 集群启动链
# 前置: 在 AQH 项目根目录执行; python 环境含 torch/pandas/pyarrow/scipy + quant_core 可导入;
#       .data/matrix 数据池水位覆盖 2005 → 最新 (依赖清单见 ../DEPLOYMENT.md)。
# 用法: bash deployment/run.sh [max_parallel]   (默认 2; 按 GPU 卡数/显存调)
set -euo pipefail
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$(cd "$SCRIPT_DIR/../../../../../.." && pwd)"

PY=${PY:-python3}
EXP=factor/panyue/abcm_research/exploration
LOG=factor/panyue/abcm_research/rounds/r2/logs
MAXPAR=${1:-2}
mkdir -p "$LOG"

echo "[r2] 0/5 selftest (合成数据, 无 matrix 依赖)"
$PY $EXP/train_r2.py selftest 2>&1 | tee "$LOG/selftest.log"

echo "[r2] 1/5 build-pack (matrix → pack + scaler 流式三遍, 一次性, 小时级)"
if [ ! -f factor/panyue/abcm_research/rounds/r2/cache/pack_weekly_r2_faithful.pt ]; then
  $PY $EXP/train_r2.py build-pack 2>&1 | tee "$LOG/build_pack.log"
else
  echo "  pack 已存在, 跳过"
fi

echo "[r2] 2/5 smoke (截断真数据 2 epoch, 验证全链路; checkpoint 落独立 checkpoints_smoke/, 不污染正式树)"
$PY $EXP/train_r2.py smoke --max-symbols 300 --max-epochs 2 --max-train-days 60 \
  2>&1 | tee "$LOG/smoke.log"

echo "[r2] 3/5 dag 训练 (2018-2025 × 5 seed, max-parallel=$MAXPAR)"
$PY $EXP/train_r2.py dag --years 2018-2025 --max-parallel "$MAXPAR" \
  2>&1 | tee "$LOG/dag.log"

echo "[r2] 4/5 infer (serving score + 16α16risk weak npz)"
$PY $EXP/train_r2.py infer --years 2018-2025 2>&1 | tee "$LOG/infer.log"

echo "[r2] 5/5 formal (5 seed 等权)"
$PY $EXP/train_r2.py formal 2>&1 | tee "$LOG/formal.log"

echo "[r2] 完成. 回收清单:"
echo "  rounds/r2/results/stage2_tree_subset/formal_weekly_r2_faithful_factor.parquet"
echo "  rounds/r2/results/stage1_serving/weekly_r2_faithful/  (score parquet + weak npz)"
echo "  rounds/r2/checkpoints/stage1/weekly_r2_faithful/"
