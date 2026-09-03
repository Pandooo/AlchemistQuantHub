#!/bin/bash
# 远端执行脚本 — ABCM 两阶段并发 (r3 v3 factor.py, 学习 rnn 模式补 5 项差距)
# Phase 1 (3 进程并发 train_only 各 1 seed) → wait → Phase 2 (1 进程 infer_only 聚合)
# v3 改动: ckpt schema 3, scaler 持久化 + serving_period + audit 4 字段 + manifest.json + jsonl 监控
#          标签前视校验 (train_asof) + ckpt PIT 校验
set -e

WORK_DIR="/home/featurize/work/aqh"
CODE_DIR="$WORK_DIR/code"
RESULTS_DIR="$WORK_DIR/results/abcm_alpha_beta_comining"
TS=$(date +%Y%m%d_%H%M%S)
MAIN_LOG="$RESULTS_DIR/main_${TS}.log"
mkdir -p "$RESULTS_DIR"

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:$PYTHONPATH"
export PYTHONUNBUFFERED=1

PY_BIN="${PY_BIN:-/environment/miniconda3/bin/python}"

ROUND_PATH="factor/research/panyue/abcm_alpha_beta_comining/rounds/r3"
ABS_ROUND="$CODE_DIR/$ROUND_PATH"
export AQH_FACTOR_ROUND_DIR="$ABS_ROUND"

PIPE_CMD="$PY_BIN agent/skills/factor/backtest/scripts/run_pipeline.py \
  --factor-py factor/research/panyue/abcm_alpha_beta_comining/exploration/factor.py \
  --round-dir $ROUND_PATH \
  --spec-md factor/research/panyue/abcm_alpha_beta_comining/SPEC.md"

{
echo "=== ABCM 两阶段并发训练 ==="
echo "时间: $(date)"
echo "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo 'N/A')"
echo "Python: $PY_BIN"
echo "Round dir: $ABS_ROUND"
echo "ABCM_HISTORY: ${AQH_ABCM_HISTORY:-3000}"
echo "ABCM_EPOCHS: ${AQH_ABCM_EPOCHS:-200}"
} | tee "$MAIN_LOG"

# 清理旧 ckpt + risk_cache + factors
rm -rf "$ABS_ROUND/checkpoints" "$ABS_ROUND/factors" 2>/dev/null || true
rm -rf /tmp/aqh_abcm_risk_cache 2>/dev/null || true
echo "✅ 清理旧产物" | tee -a "$MAIN_LOG"

# === Phase 1: 3 进程并发 train_only ===
echo "" | tee -a "$MAIN_LOG"
echo "=== Phase 1: 3 procs TRAIN_ONLY (各 1 seed) ===" | tee -a "$MAIN_LOG"
echo "Phase 1 启动: $(date)" | tee -a "$MAIN_LOG"

for i in 0 1 2; do
  ABCM_PHASE=train_only ABCM_SEED_START=$i ABCM_SEED_END=$((i+1)) ABCM_PROC_ID=$i \
    nohup bash -c "$PIPE_CMD" > "$RESULTS_DIR/phase1_p${i}_${TS}.log" 2>&1 &
  echo "  P${i} 启动 (PID $!)" | tee -a "$MAIN_LOG"
done

wait
echo "Phase 1 完成: $(date)" | tee -a "$MAIN_LOG"

# 验证 ckpt (r3 用户决策仍 D1-only)
CKPT_COUNT=$(find "$ABS_ROUND/checkpoints" -name "*.pt" 2>/dev/null | wc -l)
echo "  Ckpt 数: $CKPT_COUNT (期望 D1 8 年 × 3 seed = 24)" | tee -a "$MAIN_LOG"

# v3 audit 字段抽样
echo "  --- v3 manifest.json 抽样 ---" | tee -a "$MAIN_LOG"
find "$ABS_ROUND/checkpoints" -name "*_manifest.json" 2>/dev/null | head -2 | while read f; do
  echo "    $f:" | tee -a "$MAIN_LOG"
  $PY_BIN -c "import json; m = json.load(open('$f')); print('      ckpt_version=%d train_asof=%s val_span=%s' % (m['ckpt_version'], m['train_asof'], m['val_span']))" | tee -a "$MAIN_LOG"
done

# === Phase 2: 1 进程 infer_only ===
echo "" | tee -a "$MAIN_LOG"
echo "=== Phase 2: 1 proc INFER_ONLY (加载所有 seed + ensemble) ===" | tee -a "$MAIN_LOG"
echo "Phase 2 启动: $(date)" | tee -a "$MAIN_LOG"

ABCM_PHASE=infer_only $PIPE_CMD 2>&1 | tee "$RESULTS_DIR/phase2_${TS}.log" | tee -a "$MAIN_LOG"

echo "Phase 2 完成: $(date)" | tee -a "$MAIN_LOG"

# === 收集 ===
if [ -d "$ABS_ROUND" ]; then
  cp -a "$ABS_ROUND/." "$RESULTS_DIR/"
fi
echo "=== ALL DONE: $(date) ===" | tee -a "$MAIN_LOG"
ls -lh "$RESULTS_DIR/"
