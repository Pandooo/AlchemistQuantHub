#!/bin/bash
# 远端执行脚本 — r4 D/W Stage-1 (手工适配自 pack.py, 入口 = train_r4 fleet)
# 目标: xlstm_factorvae_multifreq (factor) | daily/weekly x 5 seed x 2018-2026, 同年5并行/跨年warm-start串行
set -e
set -o pipefail

WORK_DIR="/home/featurize/work/aqh"
CODE_DIR="$WORK_DIR/code"
RESULTS_DIR="$WORK_DIR/results/xlstm_factorvae_multifreq"
LOG_FILE="$RESULTS_DIR/run_$(date +%Y%m%d_%H%M%S).log"

mkdir -p "$RESULTS_DIR"
cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:$PYTHONPATH"
export PYTHONUNBUFFERED=1
export AQH_XLSTM_ALLOW_TRAINING=1     # 远端正式训练放行

if [ -z "${PY_BIN:-}" ] && [ -f "$WORK_DIR/PY_BIN" ]; then PY_BIN="$(cat "$WORK_DIR/PY_BIN")"; fi
if [ -z "${PY_BIN:-}" ]; then
    if [ -x "/environment/miniconda3/bin/python" ]; then PY_BIN="/environment/miniconda3/bin/python"
    elif [ -x "$WORK_DIR/envs/aqh-system-site/bin/python" ]; then PY_BIN="$WORK_DIR/envs/aqh-system-site/bin/python"
    elif [ -x "$CODE_DIR/.venv/bin/python3" ]; then PY_BIN="$CODE_DIR/.venv/bin/python3"
    else PY_BIN="python3"; fi
fi

echo "=== r4 D/W Stage-1 训练: xlstm_factorvae_multifreq ===" | tee "$LOG_FILE"
echo "时间: $(date)" | tee -a "$LOG_FILE"
echo "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo 'N/A')" | tee -a "$LOG_FILE"
echo "Python: $PY_BIN" | tee -a "$LOG_FILE"
echo "入口: train_r4.py fleet (daily,weekly x seed0-4 x 2018-2026, 同年5并行)" | tee -a "$LOG_FILE"
echo "" | tee -a "$LOG_FILE"

{ "$PY_BIN" factor/panyue/xlstm_factorvae_multifreq/exploration/train_r4.py \
    fleet --round r4 --datasets daily,weekly --seeds 0,1,2,3,4 --years 2018-2026 --max-parallel 4 ; } \
    2>&1 | tee -a "$LOG_FILE"

echo "" | tee -a "$LOG_FILE"
echo "=== 执行完成: $(date) ===" | tee -a "$LOG_FILE"

# 回收 rounds/r4 (checkpoints + logs + metrics)
R4="$CODE_DIR/factor/panyue/xlstm_factorvae_multifreq/rounds/r4"
if [ -d "$R4" ]; then
    echo "收集: rounds/r4 -> $RESULTS_DIR ..."
    mkdir -p "$RESULTS_DIR/rounds_r4"
    cp -a "$R4/checkpoints" "$RESULTS_DIR/rounds_r4/" 2>/dev/null || true
    cp -a "$R4/logs" "$RESULTS_DIR/rounds_r4/" 2>/dev/null || true
fi
echo "结果: $RESULTS_DIR"; ls -lh "$RESULTS_DIR/" 2>/dev/null
