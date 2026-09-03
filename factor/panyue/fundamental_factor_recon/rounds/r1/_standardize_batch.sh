#!/usr/bin/env bash
set -e
cd /Users/panyue/Projects/AlchemistQuantHub

SCRIPT=".venv/bin/python3 agent/skills/factor/standard/scripts/standardize.py"
ARGS="fundamental_factor_recon --origin research_replication --user panyue --eval-start 2010-01-01 --eval-end 2023-12-31"

echo "========================================="
echo "开始 13 因子批量标准化 — $(date)"
echo "========================================="

# Layer 1: 11 个叶子因子 (无跨因子依赖)
LAYER1=(
    RECON_QUART_EP
    RECON_QUART_NP_YOY
    RECON_EPTTM
    RECON_QUART_SP
    RECON_QUART_CFP
    RECON_BP
    RECON_CASH_VAL
    RECON_DIV_YIELD_TTM
    RECON_CON_EP
    RECON_QUART_ROE
    RECON_DELTA_ROE
)

echo ""
echo "===== Layer 1: ${#LAYER1[@]} 个叶子因子 ====="
for i in "${!LAYER1[@]}"; do
    FC="${LAYER1[$i]}"
    N=$((i+1))
    echo ""
    echo "----- [$N/${#LAYER1[@]}] $FC — $(date +%H:%M:%S) -----"
    $SCRIPT $ARGS --factor-code "$FC" 2>&1
    echo "✅ $FC 完成 — $(date +%H:%M:%S)"
done

# Layer 2: 2 个依赖因子 (需要 Layer 1 的 cache)
LAYER2=(
    RECON_EPTTM_ZSCORE
    RECON_PB_ROE
)

echo ""
echo "===== Layer 2: ${#LAYER2[@]} 个依赖因子 ====="
for i in "${!LAYER2[@]}"; do
    FC="${LAYER2[$i]}"
    N=$((i+12))
    echo ""
    echo "----- [$N/13] $FC — $(date +%H:%M:%S) -----"
    $SCRIPT $ARGS --factor-code "$FC" 2>&1
    echo "✅ $FC 完成 — $(date +%H:%M:%S)"
done

echo ""
echo "========================================="
echo "全部 13 因子标准化完成 — $(date)"
echo "========================================="
