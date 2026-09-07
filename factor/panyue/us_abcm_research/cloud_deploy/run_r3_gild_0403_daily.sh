#!/bin/bash
# us_abcm_research r3 daily — SPEC 0.4.3 daily 路径正式训练的远端执行脚本 (手写资产)
#
# 与 run_r3_gild_0400.sh (weekly, 一卡一 seed 三台实例) 的差别:
#   · --path daily (lookback 30, 6×5; pack/checkpoint/serving 与 weekly 物理隔离)
#   · ★ 一张 RTX 5090 跑 3 seed 同卡并行 → 必开 CUDA MPS (SPEC 0.3.42 铁律:
#     不开 MPS 多进程是时间片轮转, 3 并发 0.91× 零增益; 开了 1.615×)。
#     MPS 环境变量必须在启动训练进程**之前** export, dag 用 dict(os.environ) 传给子进程。
#   · 三个 dag 进程在同一主机上, _checkpoint_ownership 的 fcntl.flock 在本机可靠。
#
# 用法 (同一台实例上顺序执行):
#   bash run_r3_gild_0403_daily.sh pack          # data-preflight + build-pack + verify-pack (daily)
#   bash run_r3_gild_0403_daily.sh train-all     # 起 MPS, 3 seed 各一个 dag 进程, 同卡并行
#   bash run_r3_gild_0403_daily.sh train 990203  # (备用) 单 seed
#   bash run_r3_gild_0403_daily.sh infer         # 24 个 checkpoint 全部就位后、释放实例之前
#   bash run_r3_gild_0403_daily.sh status        # 只读进度 (含 MPS 是否真生效)
#
# 吞吐判据只用单 ep 墙钟 (SPEC 0.3.42), 禁用 utilization.gpu。

set -euo pipefail

FPATH="${FPATH:-daily}"
WORK_DIR="/home/featurize/work/aqh"
CODE_DIR="$WORK_DIR/code"
TRAIN="factor/panyue/us_abcm_research/exploration/train_r1.py"
ROUND_DIR="$CODE_DIR/factor/panyue/us_abcm_research/rounds/r3"
LOG_DIR="$WORK_DIR/results/us_abcm_research/logs_${FPATH}"
SEEDS_ALL="990203 3407 1729"

PHASE="${1:-status}"
SEED="${2:-}"

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:${PYTHONPATH:-}"
export PYTHONUNBUFFERED=1
export AQH_FACTOR_ROUND_DIR="$ROUND_DIR"

# PY_BIN 优先级同 0400 脚本: 显式环境变量 > $WORK_DIR/PY_BIN > aqh-5090 (torch cu128 含 sm_120) > 其余
if [ -z "${PY_BIN:-}" ] && [ -f "$WORK_DIR/PY_BIN" ]; then PY_BIN="$(cat "$WORK_DIR/PY_BIN")"; fi
if [ -z "${PY_BIN:-}" ]; then
    if [ -x "$WORK_DIR/envs/aqh-5090/bin/python" ]; then PY_BIN="$WORK_DIR/envs/aqh-5090/bin/python"
    elif [ -x "$WORK_DIR/envs/aqh-system-site/bin/python" ]; then PY_BIN="$WORK_DIR/envs/aqh-system-site/bin/python"
    elif [ -x "/environment/miniconda3/bin/python" ]; then PY_BIN="/environment/miniconda3/bin/python"
    else PY_BIN="python3"; fi
fi
if ! "$PY_BIN" -c "import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)" 2>/dev/null; then
    echo "ERROR: $PY_BIN 的 torch 不可用或不支持本机 GPU" >&2
    "$PY_BIN" -c "import torch;print(torch.__version__);print(torch.cuda.get_arch_list())" >&2 || true
    exit 3
fi

mkdir -p "$LOG_DIR"
echo "=== path=$FPATH phase=$PHASE seed=${SEED:-n/a} ==="
echo "python : $PY_BIN"
echo "gpu    : $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo N/A)"
echo "round  : $ROUND_DIR"
date

start_mps() {
    export CUDA_MPS_PIPE_DIRECTORY=/tmp/nvidia-mps
    export CUDA_MPS_LOG_DIRECTORY=/tmp/nvidia-mps-log
    mkdir -p "$CUDA_MPS_PIPE_DIRECTORY" "$CUDA_MPS_LOG_DIRECTORY"
    if pgrep -f nvidia-cuda-mps-control >/dev/null; then
        echo "mps    : control 守护已在运行"
    else
        nvidia-cuda-mps-control -d && echo "mps    : control 守护已启动"
    fi
}

launch_seed() {
    local s="$1"
    nohup "$PY_BIN" "$TRAIN" dag --path "$FPATH" --round r3 \
        --seeds "$s" --years 2019-2026 --max-parallel 1 --device cuda \
        > "$LOG_DIR/dag_seed_${s}.log" 2>&1 &
    echo "started seed=$s pid=$! log=$LOG_DIR/dag_seed_${s}.log"
}

case "$PHASE" in
  pack)
    "$PY_BIN" "$TRAIN" data-preflight --path "$FPATH" --round r3 2>&1 | tee "$LOG_DIR/preflight.log"
    "$PY_BIN" "$TRAIN" build-pack --path "$FPATH" --round r3 2>&1 | tee "$LOG_DIR/build_pack.log"
    "$PY_BIN" "$TRAIN" verify-pack --path "$FPATH" --round r3 2>&1 | tee "$LOG_DIR/verify_pack.log"
    ls -lh "$ROUND_DIR/cache/"
    ;;

  train-all)
    start_mps
    for s in $SEEDS_ALL; do launch_seed "$s"; done
    sleep 90
    echo "--- MPS server (有输出才算客户端已连上; 只有 control 没有 server = 没生效) ---"
    pgrep -af nvidia-cuda-mps-server || echo "(尚无 server —— 训练进程还没跑到 CUDA 初始化, 稍后 status 再看)"
    for s in $SEEDS_ALL; do echo "== seed $s =="; tail -n 5 "$LOG_DIR/dag_seed_${s}.log" || true; done
    ;;

  train)
    if [ -z "$SEED" ]; then echo "ERROR: train 需要 seed 参数" >&2; exit 2; fi
    start_mps
    launch_seed "$SEED"
    sleep 20; tail -n 25 "$LOG_DIR/dag_seed_${SEED}.log" || true
    ;;

  infer)
    # ★ 训练编排不含推理; 必须在释放实例之前完成 (GPU 在、pack 就是训练时那份)。
    "$PY_BIN" "$TRAIN" infer --path "$FPATH" --round r3 --years 2020-2026 --device cuda 2>&1 | tee "$LOG_DIR/infer.log"
    "$PY_BIN" "$TRAIN" verify-serving --path "$FPATH" --round r3 2>&1 | tee "$LOG_DIR/verify_serving.log" || true
    find "$ROUND_DIR/results/stage1_serving" -path "*daily*" -name "*_score.parquet" | sort
    ;;

  preroll2019)
    # SPEC 0.4.8 (用户 2026-09-06): 两路径 2019 预滚年出分, 落 stage1_serving_preroll/, 供 Stage-2 比例历史与 2020 长树。
    # 需 NFS 上两份全量 pack (0.4.0 weekly / 0.4.3 daily 建的都在)。
    ls -lh "$ROUND_DIR/cache/" | grep -E "daily|weekly"
    # 不改 train_r1.py (它在 pack 的 code_sha256 指纹里), 用外部包装脚本放行 2019 并改输出根
    for P in daily weekly; do
      "$PY_BIN" factor/panyue/us_abcm_research/exploration/infer_preroll_2019.py --path "$P" --round r3 --device cuda 2>&1 | tee "$LOG_DIR/infer_preroll_${P}.log"
    done
    find "$ROUND_DIR/results/stage1_serving_preroll" -name "*.parquet" -o -name "*.npz" | sort
    ;;

  status)
    echo "--- MPS ---"; pgrep -af "nvidia-cuda-mps" || echo "(none)"
    echo "--- checkpoints (daily) ---"
    find "$ROUND_DIR/checkpoints" -path "*${FPATH}*" -name "seed_*.pt" 2>/dev/null | sort || echo "(none)"
    echo "--- resume (训练中的年份) ---"
    find "$ROUND_DIR/checkpoints" -path "*${FPATH}*" -name "*.resume.pt" 2>/dev/null | sort || echo "(none)"
    echo "--- serving ---"
    find "$ROUND_DIR/results/stage1_serving" -path "*${FPATH}*" -name "*_score.parquet" 2>/dev/null | sort || echo "(none)"
    echo "--- 运行中的训练进程 ---"; pgrep -af "train_r1.py dag --path ${FPATH}" || echo "(none)"
    echo "--- 各 seed 日志尾部 ---"
    for f in "$LOG_DIR"/dag_seed_*.log; do [ -f "$f" ] || continue; echo "== $(basename "$f") =="; tail -n 3 "$f"; done
    ;;

  *)
    echo "ERROR: 未知 phase '$PHASE' (可用: pack | train-all | train <seed> | infer | preroll2019 | status)" >&2; exit 2 ;;
esac
echo "=== done $(date) ==="
