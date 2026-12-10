#!/bin/bash
# us_abcm_research r3 weekly — SPEC 0.4.0 gild 重训的远端执行脚本 (手写资产)
#
# 为什么不用 pack.py 生成的 run.sh: 那份跑的是通用因子 runner
# (run_factor.py + run_backtest.py) 且指向自动递增的 rounds/r4;
# 本项目是深度模型三段式流程 (build-pack -> dag -> infer) 且固定 round=r3。
#
# 用法 (每台实例各自执行):
#   bash run_r3_gild_0400.sh pack              # 只在第 1 台跑; 产物落共享 NFS
#   bash run_r3_gild_0400.sh train 990203      # 每台一个 seed, 互不相交
#   bash run_r3_gild_0400.sh infer             # 训练全部完成后, 释放实例**之前**跑
#   bash run_r3_gild_0400.sh status            # 只读进度
#
# ★ 一卡一 seed, 不开 CUDA MPS —— MPS 解决的是同卡多进程的 kernel 排队,
#   每卡单进程时没有共享对象, 开了无收益 (SPEC 0.4.0 §3.6)。
# ★ 按卡分配互不相交的 seed: _checkpoint_ownership 用 fcntl.flock,
#   跨 NFS 主机不可靠, 不能靠它防两台机器同跑一个 (year, seed)。

set -euo pipefail

WORK_DIR="/home/featurize/work/aqh"
CODE_DIR="$WORK_DIR/code"
TRAIN="factor/panyue/us_abcm_research/exploration/train_r1.py"
ROUND_DIR="$CODE_DIR/factor/panyue/us_abcm_research/rounds/r3"
LOG_DIR="$WORK_DIR/results/us_abcm_research/logs"

PHASE="${1:-status}"
SEED="${2:-}"

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:${PYTHONPATH:-}"
export PYTHONUNBUFFERED=1
export AQH_FACTOR_ROUND_DIR="$ROUND_DIR"

# ★ PY_BIN 优先级: 显式环境变量 > $WORK_DIR/PY_BIN 文件 > aqh-5090 > 其余。
#   **不能**默认 aqh-system-site 或镜像自带 python —— 它们的 torch 不含 sm_120,
#   在 RTX 5090 上会报 "not compatible with the current PyTorch installation"。
#   aqh-5090 是 torch 2.8.0+cu128, arch_list 含 sm_120 (2026-09-04 实测)。
if [ -z "${PY_BIN:-}" ] && [ -f "$WORK_DIR/PY_BIN" ]; then
    PY_BIN="$(cat "$WORK_DIR/PY_BIN")"
fi
if [ -z "${PY_BIN:-}" ]; then
    if [ -x "$WORK_DIR/envs/aqh-5090/bin/python" ]; then
        PY_BIN="$WORK_DIR/envs/aqh-5090/bin/python"
    elif [ -x "$WORK_DIR/envs/aqh-system-site/bin/python" ]; then
        PY_BIN="$WORK_DIR/envs/aqh-system-site/bin/python"
    elif [ -x "/environment/miniconda3/bin/python" ]; then
        PY_BIN="/environment/miniconda3/bin/python"
    else
        PY_BIN="python3"
    fi
fi
# 硬校验: 选中的解释器必须真能驱动本机 GPU, 否则立刻失败而不是训到一半才炸
if ! "$PY_BIN" -c "import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)" 2>/dev/null; then
    echo "ERROR: $PY_BIN 的 torch 不可用或不支持本机 GPU" >&2
    "$PY_BIN" -c "import torch;print(torch.__version__);print(torch.cuda.get_arch_list())" >&2 || true
    exit 3
fi

mkdir -p "$LOG_DIR"
echo "=== phase=$PHASE seed=${SEED:-n/a} ==="
echo "python : $PY_BIN"
echo "gpu    : $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo N/A)"
echo "round  : $ROUND_DIR"
date

case "$PHASE" in
  pack)
    # KNN240 exact mask 是全市场任务, CPU 路被围栏阻止, 必须在 CUDA 机器上建。
    # 产物落共享 NFS, 后开的实例开机即用。
    "$PY_BIN" "$TRAIN" data-preflight 2>&1 | tee "$LOG_DIR/preflight.log"
    "$PY_BIN" "$TRAIN" build-pack --path weekly --round r3 \
        2>&1 | tee "$LOG_DIR/build_pack.log"
    "$PY_BIN" "$TRAIN" verify-pack --path weekly --round r3 \
        2>&1 | tee "$LOG_DIR/verify_pack.log"
    ls -lh "$ROUND_DIR/cache/"
    ;;

  train)
    if [ -z "$SEED" ]; then echo "ERROR: train 需要 seed 参数" >&2; exit 2; fi
    # 年链 2019->2026 由 dag 内部按 warm-start 依赖串行; 单卡单进程故 max-parallel=1。
    nohup "$PY_BIN" "$TRAIN" dag --path weekly --round r3 \
        --seeds "$SEED" --years 2019-2026 \
        --max-parallel 1 --device cuda \
        > "$LOG_DIR/dag_seed_${SEED}.log" 2>&1 &
    echo "started pid=$! log=$LOG_DIR/dag_seed_${SEED}.log"
    sleep 20
    tail -n 25 "$LOG_DIR/dag_seed_${SEED}.log" || true
    ;;

  infer)
    # ★ 训练编排不含推理 —— cmd_dag / cmd_train_stage1 全文 0 处调 cmd_infer。
    #   2026-09-03 曾 40 个 checkpoint 训完即释放实例, 事后才发现 serving 从未产出。
    #   本步骤必须在释放任何实例**之前**完成 (GPU 在、pack 就是训练时那份)。
    "$PY_BIN" "$TRAIN" infer --path weekly --round r3 \
        --years 2020-2026 --device cuda 2>&1 | tee "$LOG_DIR/infer.log"
    "$PY_BIN" "$TRAIN" verify-serving --path weekly --round r3 \
        2>&1 | tee "$LOG_DIR/verify_serving.log" || true
    find "$ROUND_DIR/results/stage1_serving" -name "*_score.parquet" | sort
    ;;

  status)
    echo "--- checkpoints ---"
    find "$ROUND_DIR/checkpoints" -name "seed_*.pt" 2>/dev/null | sort || echo "(none)"
    echo "--- resume (训练中的年份) ---"
    find "$ROUND_DIR/checkpoints" -name "*.resume.pt" 2>/dev/null | sort || echo "(none)"
    echo "--- serving ---"
    find "$ROUND_DIR/results/stage1_serving" -name "*_score.parquet" 2>/dev/null | sort || echo "(none)"
    echo "--- 运行中的训练进程 ---"
    pgrep -af "train_r1.py dag" || echo "(none)"
    echo "--- 各 seed 日志尾部 ---"
    for f in "$LOG_DIR"/dag_seed_*.log; do
        [ -f "$f" ] || continue
        echo "== $(basename "$f") =="
        tail -n 3 "$f"
    done
    ;;

  *)
    echo "ERROR: 未知 phase '$PHASE' (可用: pack | train <seed> | infer | status)" >&2
    exit 2
    ;;
esac

echo "=== done $(date) ==="
