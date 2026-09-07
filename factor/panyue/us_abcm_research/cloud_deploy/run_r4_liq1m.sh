#!/bin/bash
# us_abcm_research r4 — SPEC 0.5.0 流动性域 (ADV252 ≥ $1M 或 当日截面前 80%, PIT) 全量重训的远端执行脚本 (手写资产)
#
# 与 run_r3_gild_0403_daily.sh 的差别:
#   · round r4, 变体 us_abcm_{daily,weekly}_r4_ohlcv_ohlc4_liq1m, pack/checkpoint schema 12
#   · 两台实例各跑一条路径: 实例 A `FPATH=daily`, 实例 B `FPATH=weekly`; pack 各自本机建 (路径隔离, 共享 NFS)
#   · 每台 3 seed 同卡并行 → 必开 CUDA MPS (SPEC 0.3.42 铁律)
#   · 新增数据门: matrix gild_us_eq_stock_1d_adv252 必须已同步到 NFS (sync.py data-align)
#
# 用法:
#   FPATH=daily  bash run_r4_liq1m.sh pack          # data-preflight + build-pack + verify-pack
#   FPATH=daily  bash run_r4_liq1m.sh smoke         # GPU 2 ep 冒烟 (独立 smoke 树, 不污染正式 checkpoint)
#   FPATH=daily  bash run_r4_liq1m.sh train-all     # 起 MPS, 3 seed 各一个 dag 进程
#   FPATH=daily  bash run_r4_liq1m.sh infer         # 24 checkpoint 就位后、释放之前: serving 2020-2026 + preroll 2019
#   FPATH=daily  bash run_r4_liq1m.sh status
set -euo pipefail

FPATH="${FPATH:-daily}"
ROUND="r4"
WORK_DIR="/home/featurize/work/aqh"
CODE_DIR="$WORK_DIR/code"
TRAIN="factor/panyue/us_abcm_research/exploration/train_r1.py"
ROUND_DIR="$CODE_DIR/factor/panyue/us_abcm_research/rounds/$ROUND"
LOG_DIR="$WORK_DIR/results/us_abcm_research/logs_${ROUND}_${FPATH}"
SEEDS_ALL="990203 3407 1729"

PHASE="${1:-status}"
SEED="${2:-}"

cd "$CODE_DIR"
export PYTHONPATH="$CODE_DIR:${PYTHONPATH:-}"
export PYTHONUNBUFFERED=1
export AQH_FACTOR_ROUND_DIR="$ROUND_DIR"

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

mkdir -p "$LOG_DIR" "$ROUND_DIR"
echo "=== round=$ROUND path=$FPATH phase=$PHASE seed=${SEED:-n/a} ==="
echo "python : $PY_BIN"
echo "gpu    : $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || echo N/A)"
echo "round  : $ROUND_DIR"
date

start_mps() {
    export CUDA_MPS_PIPE_DIRECTORY=/tmp/nvidia-mps
    export CUDA_MPS_LOG_DIRECTORY=/tmp/nvidia-mps-log
    mkdir -p "$CUDA_MPS_PIPE_DIRECTORY" "$CUDA_MPS_LOG_DIRECTORY"
    if pgrep -f nvidia-cuda-mps-control >/dev/null; then echo "mps    : control 守护已在运行"
    else nvidia-cuda-mps-control -d && echo "mps    : control 守护已启动"; fi
}

launch_seed() {
    local s="$1"
    nohup "$PY_BIN" "$TRAIN" dag --path "$FPATH" --round "$ROUND" \
        --seeds "$s" --years 2019-2026 --max-parallel 1 --device cuda \
        > "$LOG_DIR/dag_seed_${s}.log" 2>&1 &
    echo "started seed=$s pid=$! log=$LOG_DIR/dag_seed_${s}.log"
}

case "$PHASE" in
  pack)
    ls -d "$WORK_DIR/.data/matrix/gild_us_eq_stock_1d_adv252" >/dev/null || { echo "ERROR: NFS 缺 gild_us_eq_stock_1d_adv252, 先 sync.py data-align" >&2; exit 4; }
    "$PY_BIN" "$TRAIN" data-preflight --path "$FPATH" --round "$ROUND" 2>&1 | tee "$LOG_DIR/preflight.log"
    "$PY_BIN" "$TRAIN" build-pack --path "$FPATH" --round "$ROUND" 2>&1 | tee "$LOG_DIR/build_pack.log"
    "$PY_BIN" "$TRAIN" verify-pack --path "$FPATH" --round "$ROUND" --output "$LOG_DIR/verify_pack.json" 2>&1 | tee "$LOG_DIR/verify_pack.log"
    ls -lh "$ROUND_DIR/cache/"
    ;;
  smoke)
    "$PY_BIN" "$TRAIN" smoke --path "$FPATH" --round "$ROUND" --max-epochs 2 --device cuda 2>&1 | tee "$LOG_DIR/smoke.log"
    ;;
  train-all)
    start_mps
    for s in $SEEDS_ALL; do launch_seed "$s"; done
    sleep 90
    echo "--- MPS server (有输出才算客户端已连上) ---"
    pgrep -af nvidia-cuda-mps-server || echo "(尚无 server, 稍后 status 再看)"
    for s in $SEEDS_ALL; do echo "== seed $s =="; tail -n 5 "$LOG_DIR/dag_seed_${s}.log" || true; done
    ;;
  train)
    if [ -z "$SEED" ]; then echo "ERROR: train 需要 seed 参数" >&2; exit 2; fi
    start_mps; launch_seed "$SEED"; sleep 20; tail -n 25 "$LOG_DIR/dag_seed_${SEED}.log" || true
    ;;
  infer)
    # ★ 训练编排不含推理; 必须在释放实例之前完成。serving 2020-2026 + 2019 预滚 (Stage-2 比例历史用)
    "$PY_BIN" "$TRAIN" infer --path "$FPATH" --round "$ROUND" --years 2020-2026 --device cuda 2>&1 | tee "$LOG_DIR/infer.log"
    "$PY_BIN" "$TRAIN" verify-serving --path "$FPATH" --round "$ROUND" 2>&1 | tee "$LOG_DIR/verify_serving.log" || true
    "$PY_BIN" factor/panyue/us_abcm_research/exploration/infer_preroll_2019.py --path "$FPATH" --round "$ROUND" --device cuda 2>&1 | tee "$LOG_DIR/infer_preroll.log"
    find "$ROUND_DIR/results" -path "*${FPATH}*" -name "*_score.parquet" | sort
    ;;
  status)
    echo "--- MPS ---"; pgrep -af "nvidia-cuda-mps" || echo "(none)"
    echo "--- checkpoints ($FPATH) ---"; find "$ROUND_DIR/checkpoints" -path "*${FPATH}*" -name "seed_*.pt" 2>/dev/null | sort || echo "(none)"
    echo "--- resume ---"; find "$ROUND_DIR/checkpoints" -path "*${FPATH}*" -name "*.resume.pt" 2>/dev/null | sort || echo "(none)"
    echo "--- serving ---"; find "$ROUND_DIR/results" -path "*${FPATH}*" -name "*_score.parquet" 2>/dev/null | sort || echo "(none)"
    echo "--- 运行中的训练进程 ---"; pgrep -af "train_r1.py dag --path ${FPATH}" || echo "(none)"
    for f in "$LOG_DIR"/dag_seed_*.log; do [ -f "$f" ] || continue; echo "== $(basename "$f") =="; tail -n 3 "$f"; done
    ;;
  *) echo "ERROR: 未知 phase '$PHASE' (pack | smoke | train-all | train <seed> | infer | status)" >&2; exit 2 ;;
esac
echo "=== done $(date) ==="
