#!/bin/bash
# 远端执行脚本 — rnn_multifreq_factor GPU 并行续跑入口
# 默认按 2 个独立子因子进程并行, 每个子因子内部 3 seed 并行。
set -euo pipefail

WORK_DIR="/home/featurize/work/aqh/runs/rnn_multifreq_factor_retrain_fix_20260526_163335"
CODE_DIR="$WORK_DIR/code"
RESULTS_DIR="$WORK_DIR/results/rnn_multifreq_factor"
LOG_FILE="$RESULTS_DIR/run_$(date +%Y%m%d_%H%M%S).log"
ROUND_DIR="factor/research/panyue/rnn_multifreq_factor/rounds/r2"
FACTOR_PY="factor/research/panyue/rnn_multifreq_factor/exploration/factor.py"
SPEC_MD="factor/research/panyue/rnn_multifreq_factor/SPEC.md"

mkdir -p "$RESULTS_DIR"

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:${PYTHONPATH:-}"
export PYTHONUNBUFFERED=1
export AQH_RNN_ALLOW_TRAINING=1
export AQH_RNN_SEED_PARALLEL="${AQH_RNN_SEED_PARALLEL:-3}"
export AQH_RNN_FACTOR_PARALLEL="${AQH_RNN_FACTOR_PARALLEL:-2}"
export AQH_DISABLE_SHARED_FORWARD_RETURNS=1
unset AQH_RNN_REQUIRE_CHECKPOINTS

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

exec > >(tee -a "$LOG_FILE") 2>&1

echo "=== 开始执行: rnn_multifreq_factor (factor parallel) ==="
echo "时间: $(date)"
echo "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo 'N/A')"
echo "Python: $PY_BIN"
echo "AQH_RNN_ALLOW_TRAINING=$AQH_RNN_ALLOW_TRAINING"
echo "AQH_RNN_SEED_PARALLEL=$AQH_RNN_SEED_PARALLEL"
echo "AQH_RNN_FACTOR_PARALLEL=$AQH_RNN_FACTOR_PARALLEL"
echo "AQH_RNN_FACTOR_BATCHES=${AQH_RNN_FACTOR_BATCHES:-RNN_DAY_UNI,RNN_DAY_MULTI;RNN_MS_UNI,RNN_MS_MULTI;RNN_MULTIFREQ_AVG}"
echo ""

run_one_factor() {
    local factor_code="$1"
    local batch_no="$2"
    local safe_name
    safe_name="$(echo "$factor_code" | tr '[:upper:]' '[:lower:]')"
    local factor_log="$RESULTS_DIR/parallel_batch${batch_no}_${safe_name}_$(date +%Y%m%d_%H%M%S).log"
    local progress_file="$ROUND_DIR/logs/${safe_name}_progress.json"
    local train_log="$ROUND_DIR/logs/${safe_name}_train.log"
    local status_file="$ROUND_DIR/logs/${safe_name}_status.json"
    local metrics_file="$ROUND_DIR/logs/${safe_name}_metrics.jsonl"

    (
        export AQH_RNN_LOG_FILE="$train_log"
        export AQH_RNN_STATUS_FILE="$status_file"
        export AQH_RNN_METRICS_FILE="$metrics_file"
        echo "=== factor start: $factor_code ==="
        echo "time=$(date)"
        echo "progress_file=$progress_file"
        echo "train_log=$train_log"
        "$PY_BIN" agent/skills/factor/backtest/scripts/run_pipeline.py \
            --factor-py "$FACTOR_PY" \
            --round-dir "$ROUND_DIR" \
            --spec-md "$SPEC_MD" \
            --filter "$factor_code" \
            --progress-file "$progress_file" \
            --skip-round-summary
        echo "=== factor done: $factor_code time=$(date) ==="
    ) > "$factor_log" 2>&1
}

run_batch() {
    local batch="$1"
    local batch_no="$2"
    local pids=()
    local names=()
    local status=0

    IFS=',' read -r -a factors <<< "$batch"
    echo "=== batch ${batch_no} start: ${batch} ==="
    for factor_code in "${factors[@]}"; do
        factor_code="$(echo "$factor_code" | xargs)"
        if [ -z "$factor_code" ]; then
            continue
        fi
        while [ "${#pids[@]}" -ge "$AQH_RNN_FACTOR_PARALLEL" ]; do
            local next_pid="${pids[0]}"
            local next_name="${names[0]}"
            if wait "$next_pid"; then
                echo "factor ok: $next_name"
            else
                echo "factor failed: $next_name"
                status=1
            fi
            pids=("${pids[@]:1}")
            names=("${names[@]:1}")
        done
        echo "launch factor: $factor_code"
        run_one_factor "$factor_code" "$batch_no" &
        pids+=("$!")
        names+=("$factor_code")
    done

    for i in "${!pids[@]}"; do
        if wait "${pids[$i]}"; then
            echo "factor ok: ${names[$i]}"
        else
            echo "factor failed: ${names[$i]}"
            status=1
        fi
    done
    echo "=== batch ${batch_no} done status=${status}: ${batch} ==="
    return "$status"
}

IFS=';' read -r -a batches <<< "${AQH_RNN_FACTOR_BATCHES:-RNN_DAY_UNI,RNN_DAY_MULTI;RNN_MS_UNI,RNN_MS_MULTI;RNN_MULTIFREQ_AVG}"
batch_no=0
for batch in "${batches[@]}"; do
    batch="$(echo "$batch" | xargs)"
    if [ -z "$batch" ]; then
        continue
    fi
    batch_no=$((batch_no + 1))
    run_batch "$batch" "$batch_no"
done

echo ""
echo "=== 执行完成: $(date) ==="

# 收集结果
if [ -d "$CODE_DIR/$ROUND_DIR" ]; then
    echo "收集: $ROUND_DIR ..."
    cp -a "$CODE_DIR/$ROUND_DIR/." "$RESULTS_DIR/"
fi

echo ""
echo "结果已保存到: $RESULTS_DIR"
ls -lh "$RESULTS_DIR/"
