#!/bin/bash
# 远端执行脚本 — Mamba-FactorVAE 纯训练 (只产 checkpoint, 不做推理)
# 推理在本地完成, 不占远端 GPU 时间
set -e
set -o pipefail

WORK_DIR="/home/featurize/work/aqh"
CODE_DIR="$WORK_DIR/code"
FACTOR_DIR="$WORK_DIR/mamba_factorvae"

# 建立本地镜像目录结构: $WORK_DIR/mamba_factorvae → code 中的因子目录
FACTOR_SRC="$CODE_DIR/factor/panyue/mamba_factorvae"
if [ ! -e "$FACTOR_DIR" ] && [ -d "$FACTOR_SRC" ]; then
    ln -sfn "$FACTOR_SRC" "$FACTOR_DIR"
    echo "symlink: $FACTOR_DIR → $FACTOR_SRC"
fi
mkdir -p "$FACTOR_DIR"

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:$PYTHONPATH"
export PYTHONUNBUFFERED=1
export AQH_ROOT="$CODE_DIR"

# Python 解析
if [ -z "${PY_BIN:-}" ] && [ -f "$WORK_DIR/PY_BIN" ]; then
    PY_BIN="$(cat "$WORK_DIR/PY_BIN")"
fi
if [ -z "${PY_BIN:-}" ]; then
    if [ -x "$WORK_DIR/envs/aqh-system-site/bin/python" ]; then
        PY_BIN="$WORK_DIR/envs/aqh-system-site/bin/python"
    elif [ -x "/environment/miniconda3/bin/python" ]; then
        PY_BIN="/environment/miniconda3/bin/python"
    elif [ -x "$CODE_DIR/.venv/bin/python3" ]; then
        PY_BIN="$CODE_DIR/.venv/bin/python3"
    elif [ -x "$CODE_DIR/.venv/bin/python" ]; then
        PY_BIN="$CODE_DIR/.venv/bin/python"
    else
        PY_BIN="python3"
    fi
fi

# 训练超参 (可环境变量覆盖)
export AQH_MFVAE_TRAIN_STOCKS="${AQH_MFVAE_TRAIN_STOCKS:-512}"
export AQH_MFVAE_DATES_PER_EPOCH="${AQH_MFVAE_DATES_PER_EPOCH:-128}"

# 训练参数
DATASET="${MFVAE_DATASET:-daily}"
YEARS="${MFVAE_YEARS:-2018-2025}"
SEEDS="${MFVAE_SEEDS:-0-5}"
TRAIN_SCRIPT="factor/panyue/mamba_factorvae/exploration/train_only.py"
LOG_FILE="$FACTOR_DIR/train_$(date +%Y%m%d_%H%M%S).log"

echo "=== 开始纯训练: mamba_factorvae ===" | tee "$LOG_FILE"
echo "时间: $(date)" | tee -a "$LOG_FILE"
echo "GPU: $(nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader 2>/dev/null || echo 'N/A')" | tee -a "$LOG_FILE"
echo "Python: $PY_BIN" | tee -a "$LOG_FILE"
echo "参数: dataset=$DATASET years=$YEARS seeds=$SEEDS" | tee -a "$LOG_FILE"
echo "" | tee -a "$LOG_FILE"

"$PY_BIN" "$TRAIN_SCRIPT" \
    --dataset "$DATASET" \
    --years "$YEARS" \
    --seeds "$SEEDS" \
    2>&1 | tee -a "$LOG_FILE"

echo "" | tee -a "$LOG_FILE"
echo "=== 训练完成: $(date) ===" | tee -a "$LOG_FILE"

echo ""
echo "checkpoints:"
find "$FACTOR_DIR/rounds/r1/checkpoints" -name "*.pt" 2>/dev/null | sort
echo ""
find "$FACTOR_DIR/rounds/r1/checkpoints" -name "*.pt" 2>/dev/null | wc -l | xargs -I{} echo "共 {} 个 checkpoint"
